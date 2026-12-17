"""Server-rendered pages for the financial fraud tools. Every page needs a permission and only shows the
signed-in user's own data (administrators can additionally view everyone's, read-only)."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts import audit
from accounts.decorators import perm_required
from payments.decorators import premium_required

from .forms import DetectionSettingsForm, TransactionForm, UploadForm
from .models import AlertEvent, DetectionSettings, FraudAlert, ImportBatch, Transaction
from .permissions import mine, visible
from .queries import apply_filters
from .services import analytics, detection, importer, reports
from .services.analysis import analyse_owner, config_for

VIEW, ADD, CHANGE, DELETE = ("transactions.view_transaction", "transactions.add_transaction", "transactions.change_transaction", "transactions.delete_transaction")
IMPORT, ALERTS_VIEW, ALERTS_MANAGE, CONFIGURE = ("transactions.import_transactions", "transactions.view_fraudalert", "transactions.manage_alerts", "transactions.configure_detection")

AVOID = ["Do not assume the customer did something wrong. Unusual is not the same as fraudulent.",
         "Do not reverse, block or accuse anyone before you have verified the transaction.",
         "Do not contact the customer using details that appear only in the flagged transaction."]


def _page(request, qs, size=20):
    return Paginator(qs, size).get_page(request.GET.get("page"))


def _qs_without(request, *drop):
    p = request.GET.copy()
    for d in drop:
        p.pop(d, None)
    return p


# --------------------------------------------------------------------- transactions
@perm_required(VIEW)
@premium_required
def tx_list(request):
    base = visible(Transaction.objects.select_related("owner"), request.user)
    qs = apply_filters(base, request.GET)
    counts = {"total": base.count(), "flagged": base.exclude(risk_level__in=["", "normal"]).count(),
              "open_alerts": visible(FraudAlert.objects.all(), request.user).exclude(status="resolved").count()}
    params = _qs_without(request, "page")
    return render(request, "transactions/list.html", {
        "page_obj": _page(request, qs), "counts": counts, "params": params, "qs": params.urlencode(), "f": request.GET,
        "ordering": request.GET.get("ordering") or "-timestamp", "shared_view": request.user.has_perm("transactions.view_all_transactions"),
        "type_choices": Transaction.TYPES, "status_choices": Transaction.STATUSES, "channel_choices": Transaction.CHANNELS, "level_choices": Transaction.LEVELS,
        "filtered": any(request.GET.get(k) for k in ("q", "risk_level", "status", "tx_type", "channel", "currency", "date_from", "date_to", "min_amount", "max_amount"))})


@perm_required(VIEW)
@premium_required
def tx_export(request):
    data = reports.build_csv(apply_filters(visible(Transaction.objects.all(), request.user), request.GET))
    audit.record(request, "transactions_export", "transaction", "", "CSV export")
    r = HttpResponse(data, content_type="text/csv; charset=utf-8")
    r["Content-Disposition"] = 'attachment; filename="salamanet-transactions.csv"'
    return r


@perm_required(VIEW)
@premium_required
def tx_detail(request, pk):
    t = get_object_or_404(visible(Transaction.objects.select_related("owner"), request.user), pk=pk)
    alert = FraudAlert.objects.filter(transaction=t).first()
    return render(request, "transactions/detail.html", {
        "t": t, "alert": alert, "summary": detection.plain_summary(t.risk_level, t.risk_score or 0, t.explanations, t.baseline) if t.analysed_at else "",
        "action": detection.recommended_action(t.risk_level) if t.analysed_at else "", "avoid": AVOID, "own": t.owner_id == request.user.pk,
        "points_total": sum(r["points"] for r in t.explanations)})


@perm_required(ADD)
@premium_required
def tx_create(request):
    form = TransactionForm(request.POST or None, owner=request.user)
    if request.method == "POST" and form.is_valid():
        t = form.save(commit=False)
        t.owner, t.source = request.user, "manual"
        t.save()
        analyse_owner(request.user, {t.account_id})
        audit.record(request, "transaction_create", "transaction", t.pk, f"{t.reference} {t.currency} {t.amount}")
        t.refresh_from_db()
        messages.success(request, "Transaction saved and analysed." + (" It was flagged for review." if t.risk_level in ("suspicious", "high_risk") else ""))
        return redirect("tx_detail", pk=t.pk)
    return render(request, "transactions/form.html", {"form": form})


@perm_required(CHANGE)
@premium_required
def tx_edit(request, pk):
    t = get_object_or_404(mine(Transaction.objects.all(), request.user), pk=pk)
    old_account = t.account_id
    form = TransactionForm(request.POST or None, instance=t, owner=request.user)
    if request.method == "POST" and form.is_valid():
        t = form.save()
        analyse_owner(request.user, {old_account, t.account_id})
        audit.record(request, "transaction_update", "transaction", t.pk, t.reference)
        messages.success(request, "Changes saved and the transaction was analysed again.")
        return redirect("tx_detail", pk=t.pk)
    return render(request, "transactions/form.html", {"form": form, "t": t})


@perm_required(DELETE)
@premium_required
@require_POST
def tx_delete(request, pk):
    t = get_object_or_404(mine(Transaction.objects.all(), request.user), pk=pk)
    acct, ref = t.account_id, t.reference
    t.delete()
    analyse_owner(request.user, {acct})
    audit.record(request, "transaction_delete", "transaction", pk, ref)
    messages.success(request, f"Transaction {ref} was deleted.")
    return redirect("tx_list")


@perm_required(CHANGE)
@premium_required
@require_POST
def tx_reanalyse(request, pk):
    t = get_object_or_404(mine(Transaction.objects.all(), request.user), pk=pk)
    analyse_owner(request.user, {t.account_id})
    messages.success(request, "Analysis refreshed.")
    return redirect("tx_detail", pk=pk)


# --------------------------------------------------------------------- import wizard
def _batch(request, pk, statuses=("uploaded", "validated")):
    return get_object_or_404(mine(ImportBatch.objects.all(), request.user), pk=pk, status__in=statuses)


@perm_required(IMPORT)
@premium_required
def import_start(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            batch = importer.store_upload(request.user, form.cleaned_data["file"])
        except importer.ImportRejected as exc:
            form.add_error("file", str(exc))
        else:
            batch.column_mapping = importer.guess_mapping(list(importer.load_frame(batch).columns))
            batch.save(update_fields=["column_mapping"])
            audit.record(request, "import_upload", "import", batch.pk, f"{batch.filename} ({batch.total_rows} rows)")
            return redirect("import_map", pk=batch.pk)
    recent = visible(ImportBatch.objects.all(), request.user)[:5]
    return render(request, "transactions/import_start.html", {"form": form, "recent": recent})


@perm_required(IMPORT)
@premium_required
def import_map(request, pk):
    batch = _batch(request, pk)
    try:
        df = importer.load_frame(batch)
    except importer.ImportRejected as exc:
        messages.error(request, str(exc))
        return redirect("import_start")
    cols = list(df.columns)
    if request.method == "POST":
        allowed = {k for k, *_ in importer.FIELDS}
        mapping = {k: request.POST.get("map_" + k, "") for k in allowed}
        mapping = {k: v for k, v in mapping.items() if v and v in cols}
        defaults = {"currency": (request.POST.get("currency") or "KES").strip().upper()[:3], "dayfirst": bool(request.POST.get("dayfirst")), "status": "completed"}
        batch.column_mapping, batch.defaults = mapping, defaults
        batch.save(update_fields=["column_mapping", "defaults"])
        try:
            importer.validate(df, mapping, defaults, request.user, dayfirst=defaults["dayfirst"])
        except importer.ImportRejected as exc:
            messages.error(request, str(exc))
        else:
            batch.status = "validated"
            batch.save(update_fields=["status"])
            return redirect("import_review", pk=batch.pk)
    mapping = batch.column_mapping or importer.guess_mapping(cols)
    fields = [{"key": k, "label": l, "required": r, "help": h, "value": mapping.get(k, "")} for k, l, r, h in importer.FIELDS]
    previous = ImportBatch.objects.filter(owner=request.user, file_sha256=batch.file_sha256, status="completed").exclude(pk=batch.pk).exists()
    return render(request, "transactions/import_map.html", {
        "batch": batch, "columns": cols, "fields": fields, "preview_cols": cols, "preview_rows": df.head(8).values.tolist(), "defaults": batch.defaults or {"currency": "KES"},
        "same_file_before": previous})


@perm_required(IMPORT)
@premium_required
def import_review(request, pk):
    batch = _batch(request, pk, ("validated",))
    try:
        df = importer.load_frame(batch)
        valid, problems, summary = importer.validate(df, batch.column_mapping, batch.defaults, request.user, dayfirst=bool((batch.defaults or {}).get("dayfirst")))
    except importer.ImportRejected as exc:
        messages.error(request, str(exc))
        return redirect("import_map", pk=pk)
    preview = valid.head(8)
    return render(request, "transactions/import_review.html", {"batch": batch, "summary": summary, "problems": problems[:100], "problems_total": len(problems),
                                                                 "preview": [{"reference": r.reference, "account_id": r.account_id, "amount": r.amount, "currency": r.currency,
                                                                              "timestamp": r.timestamp.to_pydatetime(), "tx_type": r.tx_type} for r in preview.itertuples()]})


@perm_required(IMPORT)
@premium_required
@require_POST
def import_confirm(request, pk):
    batch = _batch(request, pk, ("validated",))
    try:
        importer.commit(batch)
    except importer.ImportRejected as exc:
        messages.error(request, str(exc))
        return redirect("import_map", pk=pk)
    batch.refresh_from_db()
    audit.record(request, "import_complete", "import", batch.pk, f"{batch.imported_rows} imported, {batch.rejected_rows} rejected, {batch.flagged_rows} flagged")
    messages.success(request, f"Imported {batch.imported_rows} transactions. {batch.flagged_rows} need review.")
    return redirect("import_detail", pk=batch.pk)


@perm_required(IMPORT)
@premium_required
@require_POST
def import_cancel(request, pk):
    batch = _batch(request, pk)
    importer.discard(batch, "cancelled")
    audit.record(request, "import_cancel", "import", batch.pk, batch.filename)
    messages.info(request, "Import cancelled. Nothing was imported and the temporary copy was deleted.")
    return redirect("import_start")


@perm_required("transactions.view_importbatch")
@premium_required
def import_history(request):
    return render(request, "transactions/import_history.html", {"page_obj": _page(request, visible(ImportBatch.objects.select_related("owner"), request.user), 15)})


@perm_required("transactions.view_importbatch")
@premium_required
def import_detail(request, pk):
    batch = get_object_or_404(visible(ImportBatch.objects.all(), request.user), pk=pk)
    flagged = Transaction.objects.filter(batch=batch, risk_level__in=["suspicious", "high_risk"]).order_by("-risk_score")[:10]
    return render(request, "transactions/import_detail.html", {"batch": batch, "flagged": flagged})


# --------------------------------------------------------------------- alerts
@perm_required(ALERTS_VIEW)
@premium_required
def alert_list(request):
    qs = visible(FraudAlert.objects.select_related("transaction", "owner"), request.user)
    p = request.GET
    for f in ("status", "severity"):
        if p.get(f):
            qs = qs.filter(**{f: p[f]})
    if p.get("q"):
        qs = qs.filter(Q(title__icontains=p["q"]) | Q(transaction__reference__icontains=p["q"]) | Q(transaction__account_id__icontains=p["q"]))
    params = _qs_without(request, "page")
    return render(request, "transactions/alert_list.html", {"page_obj": _page(request, qs), "f": p, "qs": params.urlencode(), "counts": analytics.alert_counts(visible(FraudAlert.objects.all(), request.user)),
                                                            "status_choices": FraudAlert.STATUS, "severity_choices": FraudAlert.SEVERITY, "filtered": any(p.get(k) for k in ("status", "severity", "q"))})


@perm_required(ALERTS_VIEW)
@premium_required
def alert_detail(request, pk):
    a = get_object_or_404(visible(FraudAlert.objects.select_related("transaction", "owner"), request.user), pk=pk)
    t = a.transaction
    return render(request, "transactions/alert_detail.html", {"a": a, "t": t, "events": a.events.select_related("actor"), "own": a.owner_id == request.user.pk,
                                                              "can_manage": request.user.has_perm(ALERTS_MANAGE) and a.owner_id == request.user.pk, "avoid": AVOID,
                                                              "resolutions": [r for r in FraudAlert.RESOLUTIONS if r[0] != "auto_cleared"]})


@perm_required(ALERTS_MANAGE)
@premium_required
@require_POST
def alert_action(request, pk):
    a = get_object_or_404(mine(FraudAlert.objects.all(), request.user), pk=pk)
    act, note, now = request.POST.get("action", ""), request.POST.get("note", "").strip()[:500], timezone.now()
    if act == "acknowledge":
        a.status, msg = "acknowledged", "Marked as being reviewed."
    elif act == "resolve":
        res = request.POST.get("resolution", "")
        if res not in {r for r, _ in FraudAlert.RESOLUTIONS if r != "auto_cleared"}:
            messages.error(request, "Say how this alert was resolved: confirmed fraud, a genuine transaction, or could not be determined.")
            return redirect("alert_detail", pk=pk)
        a.status, a.resolution, a.resolved_at, msg = "resolved", res, now, f"Resolved: {dict(FraudAlert.RESOLUTIONS)[res]}."
    elif act == "reopen":
        a.status, a.resolution, a.resolved_at, msg = "open", "", None, "Reopened."
    elif act == "note":
        if not note:
            messages.error(request, "Write a note first.")
            return redirect("alert_detail", pk=pk)
        msg = "Note added."
    else:
        raise Http404
    full = f"{msg} {note}".strip()[:500]
    a.save()
    AlertEvent.objects.create(alert=a, actor=request.user, kind=act, message=full)
    audit.record(request, f"alert_{act}", "alert", a.pk, full[:200])
    messages.success(request, msg)
    return redirect("alert_detail", pk=pk)


# --------------------------------------------------------------------- analytics, report, settings
@perm_required(VIEW)
@premium_required
def fraud_analytics(request):
    qs = visible(Transaction.objects.all(), request.user)
    s = analytics.summary(qs, days=30)
    chart = {"activity": s["activity"], "hourly": s["hourly"], "amountBins": s["amount_bins"],
             "distribution": {"labels": ["Normal", "Suspicious", "High risk"], "values": [s["normal"], s["suspicious"], s["high_risk"]], "colors": ["none", "medium", "critical"]}}
    alerts = visible(FraudAlert.objects.select_related("transaction"), request.user)
    return render(request, "transactions/analytics.html", {"s": s, "chart": chart, "alert_counts": analytics.alert_counts(alerts), "recent_alerts": alerts.exclude(status="resolved")[:5]})


@perm_required(VIEW)
@premium_required
def fraud_report(request):
    qs = visible(Transaction.objects.all(), request.user)
    pdf = reports.build_pdf(analytics.summary(qs), request.user.get_full_name() or request.user.get_username(), visible(FraudAlert.objects.all(), request.user).exclude(status="resolved").count())
    audit.record(request, "report_export", "report", "", "Fraud analytics PDF")
    r = HttpResponse(pdf, content_type="application/pdf")
    r["Content-Disposition"] = 'attachment; filename="salamanet-fraud-report.pdf"'
    return r


@perm_required(CONFIGURE)
@premium_required
def detection_settings(request):
    current = config_for(request.user)
    if request.method == "POST" and "reset" in request.POST:
        DetectionSettings.objects.filter(owner=request.user).delete()
        result = analyse_owner(request.user)
        audit.record(request, "detection_settings", "settings", request.user.pk, f"Reset to defaults; {result['analysed']} transactions re-analysed")
        messages.success(request, f"Settings reset to the defaults. {result['analysed']} transactions were analysed again.")
        return redirect("detection_settings")
    form = DetectionSettingsForm(request.POST or None, current=current)
    if request.method == "POST" and form.is_valid():
        values = {k: v for k, v in form.cleaned_data.items() if v != detection.DEFAULTS[k]}
        DetectionSettings.objects.update_or_create(owner=request.user, defaults={"values": values})
        result = analyse_owner(request.user)
        audit.record(request, "detection_settings", "settings", request.user.pk, f"{len(values)} setting(s) changed; {result['analysed']} transactions re-analysed")
        messages.success(request, f"Settings saved. {result['analysed']} transactions were analysed again with the new rules.")
        return redirect("detection_settings")
    return render(request, "transactions/settings.html", {"form": form, "groups": form.groups(), "weights": [(k, v) for k, v in detection.DEFAULTS.items() if k.endswith("_points") or k in ("z_points_extreme",)]})
