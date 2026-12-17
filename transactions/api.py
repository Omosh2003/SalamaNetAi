from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import generics
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import audit
from api.throttles import UploadThrottle

from .models import AlertEvent, DetectionSettings, FraudAlert, ImportBatch, Transaction
from .permissions import HasPerm, mine, visible
from .queries import apply_filters
from .serializers import (AlertActionSerializer, FraudAlertListSerializer, FraudAlertSerializer, ImportBatchSerializer, TransactionSerializer)
from .services import analytics, detection, importer, reports
from .services.analysis import analyse_owner, config_for


class Page(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


def filtered_transactions(request):
    return apply_filters(visible(Transaction.objects.select_related("owner"), request.user), request.query_params)


class TransactionList(generics.ListCreateAPIView):
    serializer_class = TransactionSerializer
    pagination_class = Page
    perms_by_method = {"GET": "transactions.view_transaction", "POST": "transactions.add_transaction", "HEAD": "transactions.view_transaction", "OPTIONS": "transactions.view_transaction"}
    permission_classes = [HasPerm]

    def get_queryset(self):
        return filtered_transactions(self.request)

    def perform_create(self, serializer):
        t = serializer.save(owner=self.request.user, source="api" if self.request.accepted_renderer.format != "api" else "manual")
        analyse_owner(t.owner, {t.account_id})
        t.refresh_from_db()   # so the response carries the analysis result, not a stale copy
        audit.record(self.request, "transaction_create", "transaction", t.pk, f"{t.reference} {t.currency} {t.amount}")


class TransactionDetail(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TransactionSerializer
    perms_by_method = {"GET": "transactions.view_transaction", "PUT": "transactions.change_transaction", "PATCH": "transactions.change_transaction",
                       "DELETE": "transactions.delete_transaction", "HEAD": "transactions.view_transaction", "OPTIONS": "transactions.view_transaction"}
    permission_classes = [HasPerm]

    def get_queryset(self):
        qs = Transaction.objects.select_related("owner")
        return visible(qs, self.request.user) if self.request.method in ("GET", "HEAD", "OPTIONS") else mine(qs, self.request.user)

    def perform_update(self, serializer):
        old_account = serializer.instance.account_id
        t = serializer.save()
        analyse_owner(t.owner, {old_account, t.account_id})
        t.refresh_from_db()
        audit.record(self.request, "transaction_update", "transaction", t.pk, t.reference)

    def perform_destroy(self, instance):
        owner, acct, pk, ref = instance.owner, instance.account_id, instance.pk, instance.reference
        instance.delete()
        analyse_owner(owner, {acct})
        audit.record(self.request, "transaction_delete", "transaction", pk, ref)


class TransactionReanalyse(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.change_transaction"

    def post(self, request, pk):
        t = generics.get_object_or_404(mine(Transaction.objects.all(), request.user), pk=pk)
        result = analyse_owner(t.owner, {t.account_id})
        t.refresh_from_db()
        return Response({"result": result, "transaction": TransactionSerializer(t, context={"request": request}).data})


class TransactionExport(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.view_transaction"

    def get(self, request):
        data = reports.build_csv(filtered_transactions(request))
        audit.record(request, "transactions_export", "transaction", "", "CSV export")
        r = HttpResponse(data, content_type="text/csv; charset=utf-8")
        r["Content-Disposition"] = 'attachment; filename="salamanet-transactions.csv"'
        return r


# ------------------------------------------------------------------------------ imports
class ImportList(APIView):
    permission_classes = [HasPerm]
    perms_by_method = {"GET": "transactions.view_importbatch", "POST": "transactions.import_transactions", "HEAD": "transactions.view_importbatch", "OPTIONS": "transactions.view_importbatch"}
    parser_classes = [MultiPartParser, FormParser]

    def get_throttles(self):
        return [UploadThrottle()] if self.request.method == "POST" else super().get_throttles()

    def get(self, request):
        qs = visible(ImportBatch.objects.all(), request.user)[:50]
        return Response(ImportBatchSerializer(qs, many=True).data)

    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            return Response({"file": ["Choose a CSV or XLSX file to upload."]}, status=400)
        try:
            batch = importer.store_upload(request.user, f)
            df = importer.load_frame(batch)
        except importer.ImportRejected as exc:
            return Response({"file": [str(exc)]}, status=400)
        previous = ImportBatch.objects.filter(owner=request.user, file_sha256=batch.file_sha256, status="completed").exclude(pk=batch.pk).first()
        batch.column_mapping = importer.guess_mapping(list(df.columns))
        batch.save(update_fields=["column_mapping"])
        audit.record(request, "import_upload", "import", batch.pk, f"{batch.filename} ({batch.total_rows} rows)")
        return Response({"batch": ImportBatchSerializer(batch).data, "columns": list(df.columns), "preview": df.head(10).to_dict("records"),
                         "guessed_mapping": batch.column_mapping,
                         "fields": [{"key": k, "label": l, "required": r, "help": h} for k, l, r, h in importer.FIELDS],
                         "same_file_before": bool(previous), "same_file_note": "This exact file was already imported. Rows with references you already have will be skipped, so nothing is duplicated." if previous else ""},
                        status=201)


class ImportDetail(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.view_importbatch"

    def get(self, request, pk):
        batch = generics.get_object_or_404(visible(ImportBatch.objects.all(), request.user), pk=pk)
        return Response(ImportBatchSerializer(batch).data)


class ImportValidate(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.import_transactions"
    parser_classes = [JSONParser]

    def post(self, request, pk):
        batch = generics.get_object_or_404(mine(ImportBatch.objects.all(), request.user), pk=pk, status__in=["uploaded", "validated"])
        mapping = request.data.get("mapping") or {}
        defaults = request.data.get("defaults") or {}
        allowed = {k for k, *_ in importer.FIELDS}
        mapping = {k: str(v) for k, v in mapping.items() if k in allowed and v}
        defaults = {"currency": str(defaults.get("currency", "KES"))[:3].upper(), "dayfirst": bool(defaults.get("dayfirst")), "status": "completed"}
        try:
            df = importer.load_frame(batch)
            valid, problems, summary = importer.validate(df, mapping, defaults, request.user, dayfirst=defaults["dayfirst"])
        except importer.ImportRejected as exc:
            return Response({"detail": str(exc)}, status=400)
        batch.column_mapping, batch.defaults, batch.status = mapping, defaults, "validated"
        batch.total_rows, batch.valid_rows, batch.rejected_rows = summary["total"], summary["valid"], summary["rejected"]
        batch.problems = problems[:200]
        batch.save()
        preview = [{"reference": r.reference, "account_id": r.account_id, "amount": float(r.amount), "currency": r.currency, "timestamp": r.timestamp.isoformat(), "tx_type": r.tx_type} for r in valid.head(10).itertuples()]
        return Response({"summary": summary, "problems": problems[:100], "problems_total": len(problems), "preview": preview, "batch": ImportBatchSerializer(batch).data})


class ImportConfirm(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.import_transactions"

    def post(self, request, pk):
        batch = generics.get_object_or_404(mine(ImportBatch.objects.all(), request.user), pk=pk)
        if batch.status != "validated":
            return Response({"detail": "Check the columns and preview before importing."}, status=400)
        try:
            result = importer.commit(batch)
        except importer.ImportRejected as exc:
            return Response({"detail": str(exc)}, status=400)
        batch.refresh_from_db()
        audit.record(request, "import_complete", "import", batch.pk, f"{batch.imported_rows} imported, {batch.rejected_rows} rejected, {batch.flagged_rows} flagged")
        return Response({"batch": ImportBatchSerializer(batch).data, "analysis": result})


class ImportCancel(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.import_transactions"

    def post(self, request, pk):
        batch = generics.get_object_or_404(mine(ImportBatch.objects.all(), request.user), pk=pk, status__in=["uploaded", "validated"])
        importer.discard(batch, "cancelled")
        audit.record(request, "import_cancel", "import", batch.pk, batch.filename)
        return Response(ImportBatchSerializer(batch).data)


# ------------------------------------------------------------------------------ alerts
class AlertList(generics.ListAPIView):
    serializer_class = FraudAlertListSerializer
    pagination_class = Page
    permission_classes = [HasPerm]
    perm = "transactions.view_fraudalert"

    def get_queryset(self):
        p = self.request.query_params
        qs = visible(FraudAlert.objects.select_related("transaction", "owner"), self.request.user)
        for f in ("status", "severity"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("q"):
            qs = qs.filter(Q(title__icontains=p["q"]) | Q(transaction__reference__icontains=p["q"]) | Q(transaction__account_id__icontains=p["q"]))
        return qs


class AlertDetail(APIView):
    permission_classes = [HasPerm]
    perms_by_method = {"GET": "transactions.view_fraudalert", "POST": "transactions.manage_alerts", "HEAD": "transactions.view_fraudalert", "OPTIONS": "transactions.view_fraudalert"}

    def get(self, request, pk):
        a = generics.get_object_or_404(visible(FraudAlert.objects.select_related("transaction"), request.user), pk=pk)
        return Response(FraudAlertSerializer(a, context={"request": request}).data)

    def post(self, request, pk):
        a = generics.get_object_or_404(mine(FraudAlert.objects.select_related("transaction"), request.user), pk=pk)
        s = AlertActionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        act, now = s.validated_data["action"], timezone.now()
        note = s.validated_data.get("note", "").strip()
        if act == "acknowledge":
            a.status = "acknowledged"
            msg = "Marked as being reviewed."
        elif act == "resolve":
            a.status, a.resolution, a.resolved_at = "resolved", s.validated_data["resolution"], now
            msg = f"Resolved: {a.get_resolution_display()}."
        elif act == "reopen":
            a.status, a.resolution, a.resolved_at = "open", "", None
            msg = "Reopened."
        else:
            msg = "Note added."
        if note:
            msg = f"{msg} {note}"
        a.save()
        AlertEvent.objects.create(alert=a, actor=request.user, kind=act, message=msg[:500])
        audit.record(request, f"alert_{act}", "alert", a.pk, msg[:200])
        a = FraudAlert.objects.select_related("transaction").get(pk=a.pk)
        return Response(FraudAlertSerializer(a, context={"request": request}).data)


# ------------------------------------------------------------------------------ analytics, report, settings
class Analytics(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.view_transaction"

    def get(self, request):
        qs = visible(Transaction.objects.all(), request.user)
        data = analytics.summary(qs, days=int(request.query_params.get("days", 30) or 30))
        data["alerts"] = analytics.alert_counts(visible(FraudAlert.objects.all(), request.user))
        data["recent_alerts"] = FraudAlertListSerializer(visible(FraudAlert.objects.select_related("transaction"), request.user).exclude(status="resolved")[:5], many=True).data
        return Response(data)


class ReportPDF(APIView):
    permission_classes = [HasPerm]
    perm = "transactions.view_transaction"

    def get(self, request):
        qs = visible(Transaction.objects.all(), request.user)
        s = analytics.summary(qs)
        open_alerts = visible(FraudAlert.objects.all(), request.user).exclude(status="resolved").count()
        pdf = reports.build_pdf(s, request.user.get_full_name() or request.user.get_username(), open_alerts)
        audit.record(request, "report_export", "report", "", "Fraud analytics PDF")
        r = HttpResponse(pdf, content_type="application/pdf")
        r["Content-Disposition"] = 'attachment; filename="salamanet-fraud-report.pdf"'
        return r


class DetectionConfig(APIView):
    permission_classes = [HasPerm]
    perms_by_method = {"GET": "transactions.view_transaction", "PUT": "transactions.configure_detection", "HEAD": "transactions.view_transaction", "OPTIONS": "transactions.view_transaction"}
    parser_classes = [JSONParser]

    def get(self, request):
        return Response({"defaults": detection.DEFAULTS, "current": config_for(request.user)})

    def put(self, request):
        values, errors = {}, {}
        for k, v in (request.data or {}).items():
            if k not in detection.DEFAULTS:
                errors[k] = "Unknown setting."
                continue
            try:
                val = type(detection.DEFAULTS[k])(v)
                if isinstance(val, (int, float)) and val < 0:
                    raise ValueError
                values[k] = val
            except (TypeError, ValueError):
                errors[k] = "Enter a valid non-negative value."
        merged = detection.merged_config(values)
        if merged["suspicious_at"] >= merged["high_risk_at"]:
            errors["suspicious_at"] = "The 'suspicious' threshold must be lower than the 'high risk' threshold."
        if errors:
            return Response(errors, status=400)
        DetectionSettings.objects.update_or_create(owner=request.user, defaults={"values": values})
        result = analyse_owner(request.user)
        audit.record(request, "detection_settings", "settings", request.user.pk, f"{len(values)} rule setting(s) changed; {result['analysed']} transactions re-analysed")
        return Response({"current": config_for(request.user), "reanalysed": result})
