from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts import audit
from core import stats

from payments.decorators import premium_required

from .forms import DocumentScanForm, IncidentForm, IncidentNoteForm, MessageScanForm, URLScanForm
from .models import DocumentAnalysis, Incident, MessageAnalysis, Scan
from .reports import build_csv, build_pdf
from .services import avoid_for, highlight_message, message_indicator_groups, recommendations_for, verdict_text
from .workflow import record_document_scan, record_message_scan, record_url_scan

PAGE_SIZE = 12


def incidents_for(user, write=False):
    """Own incidents, plus everyone's for roles holding 'view all incidents' (Security Analyst, Administrator)."""
    qs = Incident.objects.select_related("user")
    return qs if user.has_perm("scanner.view_all_incidents") else qs.filter(user=user)


def _paginate(request, queryset, size=PAGE_SIZE):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def _query_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()


# ------------------------------------------------------------------ step 1: choose
@login_required
@premium_required
def check_hub(request):
    return render(request, "scanner/hub.html")


# ---------------------------------------------------------------- URL scanner
@login_required
@premium_required
def scan_url(request):
    initial = {"url": request.GET.get("url", "")[:2048]} if request.method != "POST" else None
    form = URLScanForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        obj = record_url_scan(request.user, form.cleaned_data["url"], request)
        return redirect("scan_detail", scan_id=obj.pk)
    recent = Scan.objects.filter(user=request.user)[:5]
    return render(request, "scanner/scan.html", {"form": form, "recent": recent})


@login_required
@premium_required
def scan_detail(request, scan_id):
    scan = get_object_or_404(Scan, pk=scan_id, user=request.user)
    return render(request, "scanner/detail.html", {
        "scan": scan, "recommendations": recommendations_for("url", scan.risk_level), "found": verdict_text(scan.risk_level)[0], "susp": verdict_text(scan.risk_level)[1], "avoid": avoid_for("url", scan.risk_level), 
        "incident": Incident.objects.filter(user=request.user, source_kind="url", source_id=scan.pk).first()})


# ------------------------------------------------------------------- history
@login_required
@premium_required
def scan_history(request):
    q = request.GET.get("q", "").strip()
    verdict = request.GET.get("verdict", "")
    models = {
        "url": (Scan, ("normalized_host", "submitted_url")),
        "message": (MessageAnalysis, ("subject", "content")),
        "document": (DocumentAnalysis, ("original_name", "sha256")),
    }
    tab = request.GET.get("tab", "")
    if tab not in models:
        tab = "url"
        if q:  # global search: land on the first tab that has a match
            for key, (m, flds) in models.items():
                cond = Q()
                for f in flds:
                    cond |= Q(**{f + "__icontains": q})
                if m.objects.filter(user=request.user).filter(cond).exists():
                    tab = key
                    break
    counts = {k: m.objects.filter(user=request.user).count() for k, (m, _) in models.items()}
    model, fields = models[tab]
    qs = model.objects.filter(user=request.user)
    if q:
        cond = Q()
        for f in fields:
            cond |= Q(**{f + "__icontains": q})
        qs = qs.filter(cond)
    if verdict == "suspicious":
        qs = qs.filter(verdict__in=["suspicious", "malicious"])
    elif verdict == "none":
        qs = qs.exclude(verdict__in=["suspicious", "malicious"])
    return render(request, "scanner/history.html", {
        "tab": tab, "q": q, "verdict": verdict, "counts": counts, "page_obj": _paginate(request, qs),
        "qs": _query_without_page(request)})


# ------------------------------------------------------------ message scanner
@login_required
@premium_required
def scan_message(request):
    form = MessageScanForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        obj = record_message_scan(request.user, d["message_type"], d["subject"], d["content"], request)
        return redirect("message_detail", analysis_id=obj.pk)
    return render(request, "scanner/message_scan.html", {"form": form})


@login_required
@premium_required
def message_detail(request, analysis_id):
    obj = get_object_or_404(MessageAnalysis, pk=analysis_id, user=request.user)
    return render(request, "scanner/message_detail.html", {
        "analysis": obj, "highlighted": highlight_message(obj.content),
        "groups": message_indicator_groups((obj.subject + "\n" if obj.subject else "") + obj.content),
        "recommendations": recommendations_for("message", obj.risk_level), "found": verdict_text(obj.risk_level)[0], "susp": verdict_text(obj.risk_level)[1], "avoid": avoid_for("message", obj.risk_level), 
        "incident": Incident.objects.filter(user=request.user, source_kind="message", source_id=obj.pk).first()})


# ----------------------------------------------------------- document scanner
@login_required
@premium_required
def scan_document(request):
    form = DocumentScanForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            obj = record_document_scan(request.user, form.cleaned_data["file"], request)
        except ValueError as exc:
            form.add_error("file", str(exc))
        else:
            return redirect("document_detail", analysis_id=obj.pk)
    return render(request, "scanner/document_scan.html", {"form": form, "recent": DocumentAnalysis.objects.filter(user=request.user)[:5]})


@login_required
@premium_required
def document_detail(request, analysis_id):
    obj = get_object_or_404(DocumentAnalysis, pk=analysis_id, user=request.user)
    return render(request, "scanner/document_detail.html", {
        "analysis": obj, "recommendations": recommendations_for("document", obj.risk_level), "found": verdict_text(obj.risk_level)[0], "susp": verdict_text(obj.risk_level)[1], "avoid": avoid_for("document", obj.risk_level), 
        "incident": Incident.objects.filter(user=request.user, source_kind="document", source_id=obj.pk).first()})


# ------------------------------------------------------------------ incidents
@login_required
def incident_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    severity = request.GET.get("severity", "")
    can_all = request.user.has_perm("scanner.view_all_incidents")
    scope = request.GET.get("scope", "mine") if can_all else "mine"
    qs = incidents_for(request.user) if scope == "all" else Incident.objects.filter(user=request.user)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if status in dict(Incident.STATUS):
        qs = qs.filter(status=status)
    if severity == "high":  # "High and above" is the common triage view
        qs = qs.filter(severity__in=["high", "critical"])
    elif severity in dict(Incident.SEVERITY):
        qs = qs.filter(severity=severity)
    return render(request, "scanner/incidents.html", {
        "page_obj": _paginate(request, qs), "q": q, "status": status, "severity": severity, "scope": scope, "can_all": can_all,
        "s": stats.summary(request.user), "qs": _query_without_page(request),
        "status_choices": Incident.STATUS, "severity_choices": Incident.SEVERITY})


@login_required
def incident_detail(request, incident_id):
    incident = get_object_or_404(incidents_for(request.user), pk=incident_id)
    source_url = None
    if incident.source_kind and incident.source_id:
        name = {"url": "scan_detail", "message": "message_detail", "document": "document_detail"}[incident.source_kind]
        model = {"url": Scan, "message": MessageAnalysis, "document": DocumentAnalysis}[incident.source_kind]
        if model.objects.filter(pk=incident.source_id, user=incident.user).exists() and (incident.user_id == request.user.pk or request.user.has_perm("scanner.view_all_incidents")):
            source_url = reverse(name, args=[incident.source_id])
    return render(request, "scanner/incident_detail.html", {
        "incident": incident, "events": incident.events.all(), "note_form": IncidentNoteForm(), "source_url": source_url})


@login_required
def incident_create(request):
    form = IncidentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        incident = form.save(commit=False)
        incident.user = request.user
        incident.apply_status(incident.status)
        incident.save()
        incident.log("created", "Incident reported manually.")
        audit.record(request, "incident_create", "incident", incident.pk, incident.title)
        messages.success(request, "Incident reported.")
        return redirect("incident_detail", incident_id=incident.pk)
    return render(request, "scanner/incident_form.html", {"form": form})


@login_required
def incident_update(request, incident_id):
    incident = get_object_or_404(incidents_for(request.user), pk=incident_id)
    old = {"status": incident.status, "severity": incident.severity, "title": incident.title, "description": incident.description}
    form = IncidentForm(request.POST or None, instance=incident)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        updated.apply_status(updated.status)
        updated.save()
        if old["status"] != updated.status:
            updated.log("status", f"Status changed from {dict(Incident.STATUS)[old['status']]} to {updated.get_status_display()}.")
        if old["severity"] != updated.severity:
            updated.log("severity", f"Severity changed from {dict(Incident.SEVERITY)[old['severity']]} to {updated.get_severity_display()}.")
        if old["title"] != updated.title or old["description"] != updated.description:
            updated.log("edited", "Title or description edited.")
        audit.record(request, "incident_update", "incident", incident.pk, incident.title)
        messages.success(request, "Incident updated.")
        return redirect("incident_detail", incident_id=incident.pk)
    return render(request, "scanner/incident_form.html", {"form": form, "incident": incident})


@login_required
@require_POST
def incident_note(request, incident_id):
    incident = get_object_or_404(incidents_for(request.user), pk=incident_id)
    form = IncidentNoteForm(request.POST)
    if form.is_valid():
        incident.log("note", form.cleaned_data["note"])
        audit.record(request, "incident_note", "incident", incident.pk, incident.title)
        messages.success(request, "Note added to the incident history.")
    else:
        messages.error(request, "Write a note of up to 500 characters before adding it.")
    return redirect("incident_detail", incident_id=incident.pk)


@login_required
@require_POST
def incident_delete(request, incident_id):
    incident = get_object_or_404(incidents_for(request.user), pk=incident_id)
    if incident.user_id != request.user.pk and not request.user.has_perm("scanner.delete_incident"):
        raise PermissionDenied("Only the person who owns an incident, or an administrator, can delete it.")
    audit.record(request, "incident_delete", "incident", incident.pk, incident.title)
    incident.delete()
    messages.success(request, "Incident deleted.")
    return redirect("incidents")


# -------------------------------------------------------------------- reports
@login_required
@premium_required
def reports_index(request):
    s = stats.summary(request.user)
    chart = {"activity": stats.daily_activity(request.user, 30),
             "types": {"labels": ["URLs", "Messages", "Documents"],
                       "total": [s["totals"]["url"], s["totals"]["message"], s["totals"]["document"]],
                       "flagged": [s["flagged_by_type"]["url"], s["flagged_by_type"]["message"], s["flagged_by_type"]["document"]]}}
    return render(request, "scanner/reports.html", {
        "s": s, "chart": chart,
        "recent_scans": Scan.objects.filter(user=request.user)[:5],
        "recent_docs": DocumentAnalysis.objects.filter(user=request.user)[:5],
        "recent_msgs": MessageAnalysis.objects.filter(user=request.user)[:5]})


@login_required
@premium_required
def export_csv(request, kind):
    u = request.user
    if kind == "urls":
        header = ["id", "created_at", "url", "host", "verdict", "score", "findings"]
        rows = [[o.pk, o.created_at.isoformat(), o.submitted_url, o.normalized_host, o.verdict, o.score, " | ".join(o.findings)] for o in Scan.objects.filter(user=u)]
    elif kind == "messages":
        header = ["id", "created_at", "type", "subject", "verdict", "score", "findings"]
        rows = [[o.pk, o.created_at.isoformat(), o.message_type, o.subject, o.verdict, o.score, " | ".join(o.findings)] for o in MessageAnalysis.objects.filter(user=u)]
    elif kind == "documents":
        header = ["id", "created_at", "file", "type", "size_bytes", "sha256", "verdict", "score", "findings"]
        rows = [[o.pk, o.created_at.isoformat(), o.original_name, o.detected_type, o.file_size, o.sha256, o.verdict, o.score, " | ".join(o.findings)] for o in DocumentAnalysis.objects.filter(user=u)]
    elif kind == "incidents":
        header = ["id", "created_at", "title", "severity", "status", "resolved_at", "description"]
        rows = [[o.pk, o.created_at.isoformat(), o.title, o.severity, o.status, o.resolved_at.isoformat() if o.resolved_at else "", o.description] for o in Incident.objects.filter(user=u)]
    else:
        raise Http404
    resp = HttpResponse(build_csv(header, rows), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="salamanet-{kind}.csv"'
    return resp


@login_required
@premium_required
def report_download(request, kind, analysis_id):
    disclaimer = "Automated heuristic report produced by SalamaNet AI. Findings are indicators from transparent rules; they are not a guarantee that an item is safe or malicious."
    if kind == "url":
        obj = get_object_or_404(Scan, pk=analysis_id, user=request.user)
        title, facts = "URL Analysis Report", [("URL", obj.submitted_url), ("Host", obj.normalized_host), ("Result", obj.get_verdict_display()), ("Analysed", obj.created_at.strftime("%d %b %Y %H:%M"))]
        recs = recommendations_for("url", obj.risk_level)
    elif kind == "document":
        obj = get_object_or_404(DocumentAnalysis, pk=analysis_id, user=request.user)
        title, facts = "Document Analysis Report", [("File", obj.original_name), ("Type", obj.detected_type.upper()), ("Size", f"{obj.file_size} bytes"), ("SHA-256", obj.sha256), ("Result", obj.get_verdict_display()), ("Analysed", obj.created_at.strftime("%d %b %Y %H:%M"))]
        recs = recommendations_for("document", obj.risk_level)
    elif kind == "message":
        obj = get_object_or_404(MessageAnalysis, pk=analysis_id, user=request.user)
        title, facts = "Message Analysis Report", [("Type", obj.get_message_type_display()), ("Subject", obj.subject or "None"), ("Result", obj.get_verdict_display()), ("Analysed", obj.created_at.strftime("%d %b %Y %H:%M"))]
        recs = recommendations_for("message", obj.risk_level)
    else:
        return HttpResponse(status=404)
    pdf = build_pdf(title, obj, facts, obj.findings, recs, disclaimer)
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="salamanet-{kind}-report-{analysis_id}.pdf"'
    return resp
