from django.conf import settings
from django.db import models
from django.utils import timezone


def risk_level_for(score, verdict="", antivirus_ran=True):
    """Map a rule score (and verdict) to a display level.

    The score is a transparent rule tally, not a probability. A low score never
    means "safe"; the lowest level is deliberately named "No indicators".
    """
    if verdict == "malicious":
        return "critical"
    if score >= 60:
        return "high"
    if score >= 25 or verdict == "suspicious":
        return "medium"
    if score > 0:
        return "low"
    if not antivirus_ran:
        return "unknown"  # nothing found, but a key check could not run: say "inconclusive"
    return "none"


RISK_LABELS = {
    "critical": "Critical",
    "high": "High risk",
    "medium": "Suspicious",
    "low": "Low risk indicators",
    "none": "No indicators found",
    "unknown": "Inconclusive",
}


class RiskMixin:
    antivirus_ran = True  # only documents can lack an antivirus check

    @property
    def risk_level(self):
        return risk_level_for(self.score, self.verdict, self.antivirus_ran)

    @property
    def risk_label(self):
        return RISK_LABELS[self.risk_level]


class Scan(RiskMixin, models.Model):
    VERDICTS = [("safe", "No indicators found"), ("suspicious", "Suspicious indicators found")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="scans")
    submitted_url = models.URLField(max_length=2048)
    normalized_host = models.CharField(max_length=255)
    verdict = models.CharField(max_length=20, choices=VERDICTS)
    score = models.PositiveSmallIntegerField(default=0)
    findings = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.normalized_host} — {self.verdict}"


class DocumentAnalysis(RiskMixin, models.Model):
    VERDICTS = [("inconclusive", "Inconclusive"), ("suspicious", "Suspicious"), ("malicious", "Malicious signature detected")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="document_analyses")
    original_name = models.CharField(max_length=255)
    file_size = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64)
    detected_type = models.CharField(max_length=100, blank=True)
    verdict = models.CharField(max_length=20, choices=VERDICTS, default="inconclusive")
    score = models.PositiveSmallIntegerField(default=0)
    findings = models.JSONField(default=list, blank=True)
    extracted_text_preview = models.TextField(blank=True)
    antivirus_ran = models.BooleanField(default=False, help_text="True only if an antivirus engine scanned the file and finished.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.original_name} — {self.verdict}"


class MessageAnalysis(RiskMixin, models.Model):
    TYPES = [("sms", "SMS"), ("whatsapp", "WhatsApp message"), ("email", "Email"), ("social", "Social media message")]
    VERDICTS = [("inconclusive", "Inconclusive"), ("suspicious", "Suspicious")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="message_analyses")
    message_type = models.CharField(max_length=10, choices=TYPES, default="sms")
    subject = models.CharField(max_length=255, blank=True)
    content = models.TextField()
    verdict = models.CharField(max_length=20, choices=VERDICTS, default="inconclusive")
    score = models.PositiveSmallIntegerField(default=0)
    findings = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Incident(models.Model):
    STATUS = [("open", "Open"), ("investigating", "Investigating"), ("resolved", "Resolved")]
    SEVERITY = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
    SOURCE_KINDS = [("url", "URL scan"), ("message", "Message analysis"), ("document", "Document analysis")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="incidents")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=10, choices=SEVERITY, default="medium")
    status = models.CharField(max_length=20, choices=STATUS, default="open")
    source_kind = models.CharField(max_length=10, choices=SOURCE_KINDS, blank=True)
    source_id = models.PositiveIntegerField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("view_all_incidents", "Can view and update incidents of all users")]

    def __str__(self):
        return self.title

    def log(self, kind, message):
        return IncidentEvent.objects.create(incident=self, kind=kind, message=message)

    def apply_status(self, new_status):
        """Keep resolved_at consistent with status."""
        if new_status == "resolved" and not self.resolved_at:
            self.resolved_at = timezone.now()
        elif new_status != "resolved":
            self.resolved_at = None


class IncidentEvent(models.Model):
    KINDS = [("created", "Created"), ("status", "Status changed"), ("severity", "Severity changed"), ("edited", "Edited"), ("note", "Note")]
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=10, choices=KINDS)
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
