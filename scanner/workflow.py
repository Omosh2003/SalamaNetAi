"""Shared record-keeping used by the web views and the REST API.

Keeping this in one place guarantees that a scan made through the form, the
dashboard quick-scan or the API creates the same records and the same incident.
"""
from django.utils.text import get_valid_filename

from accounts import audit

from .models import DocumentAnalysis, Incident, MessageAnalysis, Scan
from .services import analyze_document, analyze_message, analyze_url


def _flag_incident(user, kind, obj, title, description, severity):
    """Create one incident per flagged analysis (idempotent per source object)."""
    incident, created = Incident.objects.get_or_create(
        user=user, source_kind=kind, source_id=obj.pk,
        defaults={"title": title[:200], "description": description, "severity": severity},
    )
    if created:
        incident.log("created", "Incident opened automatically from an analysis result.")
    return incident


def record_url_scan(user, url, request=None):
    a = analyze_url(url)
    obj = Scan.objects.create(
        user=user, submitted_url=url, normalized_host=a["host"],
        verdict=a["verdict"], score=a["score"], findings=a["findings"],
    )
    audit.record(request, "scan_url", "scan", obj.pk, f"{obj.normalized_host}: {obj.risk_label}", actor=user)
    if obj.verdict == "suspicious":
        _flag_incident(
            user, "url", obj, f"Suspicious URL flagged: {obj.normalized_host}",
            "Automated URL analysis: " + "; ".join(obj.findings),
            "high" if obj.score >= 60 else "medium",
        )
    return obj


def record_message_scan(user, message_type, subject, content, request=None):
    a = analyze_message((subject + "\n" if subject else "") + content)
    obj = MessageAnalysis.objects.create(
        user=user, message_type=message_type, subject=subject, content=content,
        verdict=a["verdict"], score=a["score"], findings=a["findings"],
    )
    audit.record(request, "scan_message", "message", obj.pk, f"{obj.get_message_type_display()}: {obj.risk_label}", actor=user)
    if obj.verdict == "suspicious":
        _flag_incident(
            user, "message", obj, f"Suspicious {obj.get_message_type_display()} detected",
            "Automated message analysis: " + "; ".join(obj.findings),
            "high" if obj.score >= 60 else "medium",
        )
    return obj


def record_document_scan(user, uploaded_file, request=None):
    """Raises ValueError (message safe to show) if the file is rejected."""
    a = analyze_document(uploaded_file)
    obj = DocumentAnalysis.objects.create(
        user=user, original_name=get_valid_filename(a["name"])[:255], file_size=a["size"],
        sha256=a["sha256"], detected_type=a["detected_type"], verdict=a["verdict"],
        score=a["score"], findings=a["findings"], extracted_text_preview=a["preview"], antivirus_ran=a["antivirus_ran"],
    )
    audit.record(request, "scan_document", "document", obj.pk, f"{obj.original_name} ({obj.sha256[:12]}...): {obj.risk_label}", actor=user)
    if obj.verdict in {"suspicious", "malicious"}:
        _flag_incident(
            user, "document", obj, f"Document flagged: {obj.original_name}",
            f"Automated document analysis flagged SHA-256 {obj.sha256}. Findings: {'; '.join(obj.findings)}",
            "critical" if obj.verdict == "malicious" else ("high" if obj.score >= 60 else "medium"),
        )
    return obj
