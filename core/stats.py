"""Aggregate a user's real analysis data for the dashboard, reports and API.

Nothing here is invented: every number is a count over the user's own rows.
"Malicious" only ever comes from an antivirus signature match on a document.
"No indicators" means the available rules found nothing; it is not a safety claim.
"""
from datetime import timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from scanner.models import DocumentAnalysis, Incident, MessageAnalysis, Scan


def summary(user):
    scans = Scan.objects.filter(user=user)
    msgs = MessageAnalysis.objects.filter(user=user)
    docs = DocumentAnalysis.objects.filter(user=user)
    incidents = Incident.objects.filter(user=user)

    url_susp = scans.filter(verdict="suspicious").count()
    msg_susp = msgs.filter(verdict="suspicious").count()
    doc_susp = docs.filter(verdict="suspicious").count()
    doc_mal = docs.filter(verdict="malicious").count()
    totals = {"url": scans.count(), "message": msgs.count(), "document": docs.count()}
    total = sum(totals.values())
    suspicious = url_susp + msg_susp + doc_susp
    return {
        "total": total, "totals": totals,
        "no_indicators": total - suspicious - doc_mal,
        "suspicious": suspicious, "malicious": doc_mal,
        "flagged_by_type": {"url": url_susp, "message": msg_susp, "document": doc_susp + doc_mal},
        "open_incidents": incidents.exclude(status="resolved").count(),
        "critical_open": incidents.exclude(status="resolved").filter(severity__in=["high", "critical"]).count(),
        "incidents_total": incidents.count(),
        "incidents_by_status": {k: incidents.filter(status=k).count() for k, _ in Incident.STATUS},
        "incidents_by_severity": {k: incidents.filter(severity=k).count() for k, _ in Incident.SEVERITY},
    }


def daily_activity(user, days=14):
    """Analyses per day (all three kinds) for the last `days` days, zero-filled."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    counts = {}
    for model in (Scan, MessageAnalysis, DocumentAnalysis):
        rows = (model.objects.filter(user=user, created_at__date__gte=start)
                .annotate(d=TruncDate("created_at")).values("d").annotate(n=Count("id")))
        for r in rows:
            counts[r["d"]] = counts.get(r["d"], 0) + r["n"]
    labels, values = [], []
    for i in range(days):
        d = start + timedelta(days=i)
        labels.append(d.strftime("%d %b"))
        values.append(counts.get(d, 0))
    return {"labels": labels, "values": values}


def recent_activity(user, limit=8):
    """Merged, newest-first feed of real events."""
    items = []
    for s in Scan.objects.filter(user=user)[:limit]:
        items.append({"when": s.created_at, "icon": "bi-link-45deg", "level": s.risk_level,
                      "text": f"URL checked: {s.normalized_host}", "detail": s.risk_label,
                      "url": reverse("scan_detail", args=[s.pk])})
    for m in MessageAnalysis.objects.filter(user=user)[:limit]:
        items.append({"when": m.created_at, "icon": "bi-chat-left-text", "level": m.risk_level,
                      "text": f"{m.get_message_type_display()} analysed", "detail": m.risk_label,
                      "url": reverse("message_detail", args=[m.pk])})
    for d in DocumentAnalysis.objects.filter(user=user)[:limit]:
        items.append({"when": d.created_at, "icon": "bi-file-earmark-lock", "level": d.risk_level,
                      "text": f"File inspected: {d.original_name}", "detail": d.risk_label,
                      "url": reverse("document_detail", args=[d.pk])})
    for i in Incident.objects.filter(user=user)[:limit]:
        items.append({"when": i.created_at, "icon": "bi-shield-exclamation", "level": i.severity,
                      "text": f"Incident opened: {i.title}", "detail": i.get_severity_display() + " severity",
                      "url": reverse("incident_detail", args=[i.pk])})
    items.sort(key=lambda x: x["when"], reverse=True)
    return items[:limit]


def recommendations(user, s=None):
    """Next-step suggestions derived from the user's own data."""
    s = s or summary(user)
    recs = []
    if s["total"] == 0:
        recs.append({"icon": "bi-rocket-takeoff", "title": "Run your first check",
                     "body": "Paste a link you were sent, or a message you are unsure about.",
                     "url": reverse("scan"), "cta": "Check a link"})
    if s["critical_open"]:
        recs.append({"icon": "bi-exclamation-octagon", "title": f"{s['critical_open']} high-severity incident(s) still open",
                     "body": "Review them and record what you have done.",
                     "url": reverse("incidents") + "?severity=high", "cta": "Review incidents"})
    if s["suspicious"] and not s["critical_open"]:
        recs.append({"icon": "bi-flag", "title": "Some results were flagged",
                     "body": "Open the flagged items and follow the recommended actions.",
                     "url": reverse("scan_history") + "?verdict=suspicious", "cta": "See flagged items"})
    if s["totals"]["document"] == 0:
        recs.append({"icon": "bi-file-earmark-arrow-up", "title": "Inspect a suspicious attachment",
                     "body": "Upload a PDF, Office file or web page to check its content and fingerprint.",
                     "url": reverse("document_scan"), "cta": "Inspect a file"})
    recs.append({"icon": "bi-mortarboard", "title": "Spot scams before they work",
                 "body": "Short guides on phishing, mobile-money fraud and fake job offers.",
                 "url": reverse("education"), "cta": "Open the learning centre"})
    return recs[:4]


def notifications(user, limit=6):
    """Notifications are derived from real records: high/critical open incidents and
    recent flagged results. Read state is a timestamp kept in the session."""
    items = []
    for i in Incident.objects.filter(user=user, severity__in=["high", "critical"]).exclude(status="resolved")[:limit]:
        items.append({"when": i.created_at, "icon": "bi-shield-exclamation", "level": i.severity,
                      "text": i.title, "detail": f"{i.get_severity_display()} severity, {i.get_status_display().lower()}",
                      "url": reverse("incident_detail", args=[i.pk])})
    week = timezone.now() - timedelta(days=7)
    for s in Scan.objects.filter(user=user, verdict="suspicious", created_at__gte=week)[:limit]:
        items.append({"when": s.created_at, "icon": "bi-link-45deg", "level": "medium",
                      "text": f"Suspicious link: {s.normalized_host}", "detail": "Flagged by URL rules",
                      "url": reverse("scan_detail", args=[s.pk])})
    items.sort(key=lambda x: x["when"], reverse=True)
    return items[:limit]
