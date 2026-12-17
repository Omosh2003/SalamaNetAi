from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q


class ImportBatch(models.Model):
    """One uploaded dataset, from upload through preview to import (or cancellation)."""
    STATUS = [("uploaded", "Waiting for column check"), ("validated", "Checked, ready to import"),
              ("completed", "Imported"), ("failed", "Failed"), ("cancelled", "Cancelled")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="import_batches")
    filename = models.CharField(max_length=255)
    file_format = models.CharField(max_length=10)
    file_sha256 = models.CharField(max_length=64, db_index=True)
    stored_name = models.CharField(max_length=100, blank=True, help_text="Temporary copy, removed once the import finishes or is cancelled.")
    status = models.CharField(max_length=12, choices=STATUS, default="uploaded")
    column_mapping = models.JSONField(default=dict, blank=True)
    defaults = models.JSONField(default=dict, blank=True)
    total_rows = models.PositiveIntegerField(default=0)
    valid_rows = models.PositiveIntegerField(default=0)
    imported_rows = models.PositiveIntegerField(default=0)
    rejected_rows = models.PositiveIntegerField(default=0)
    duplicate_rows = models.PositiveIntegerField(default=0)
    flagged_rows = models.PositiveIntegerField(default=0)
    problems = models.JSONField(default=list, blank=True, help_text="First rejected rows with the reason, for review.")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("import_transactions", "Can import transaction datasets")]

    def __str__(self):
        return f"{self.filename} ({self.get_status_display()})"


class Transaction(models.Model):
    TYPES = [("payment", "Payment"), ("transfer", "Transfer"), ("withdrawal", "Withdrawal"), ("deposit", "Deposit"),
             ("airtime", "Airtime purchase"), ("bill", "Bill payment"), ("other", "Other")]
    STATUSES = [("completed", "Completed"), ("pending", "Pending"), ("failed", "Failed"), ("reversed", "Reversed")]
    CHANNELS = [("mobile_money", "Mobile money"), ("card", "Card"), ("bank", "Bank transfer"), ("agent", "Agent"),
                ("online", "Online"), ("ussd", "USSD"), ("other", "Other")]
    SOURCES = [("manual", "Entered manually"), ("import", "Imported dataset"), ("api", "API")]
    LEVELS = [("normal", "Normal"), ("suspicious", "Suspicious"), ("high_risk", "High risk")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions")
    batch = models.ForeignKey(ImportBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="transactions")
    reference = models.CharField(max_length=64, validators=[RegexValidator(r"^[\w\-./:#]+$", "Use letters, numbers and - _ . / : # only.")])
    account_id = models.CharField("Customer or account", max_length=64)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, default="KES", validators=[RegexValidator(r"^[A-Z]{3}$", "Use a 3-letter currency code such as KES.")])
    tx_type = models.CharField("Type", max_length=12, choices=TYPES, default="other")
    timestamp = models.DateTimeField()
    status = models.CharField(max_length=10, choices=STATUSES, default="completed")
    counterparty = models.CharField("Merchant or recipient", max_length=120, blank=True)
    location = models.CharField(max_length=120, blank=True)
    channel = models.CharField("Payment channel", max_length=14, choices=CHANNELS, default="other")
    source = models.CharField(max_length=8, choices=SOURCES, default="manual")
    # Analysis results. risk_score is a transparent rule tally, NOT a probability of fraud.
    risk_score = models.PositiveSmallIntegerField(null=True, blank=True)
    risk_level = models.CharField(max_length=12, choices=LEVELS, blank=True)
    explanations = models.JSONField(default=list, blank=True)
    baseline = models.CharField(max_length=12, blank=True, help_text="'established' or 'insufficient' account history")
    duplicates_in_file = models.PositiveSmallIntegerField(default=0, help_text="Extra rows in the uploaded file that reused this reference (rejected).")
    analysed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-timestamp", "-id"]
        permissions = [("view_all_transactions", "Can view transactions of all users"),
                       ("configure_detection", "Can change fraud detection settings")]
        constraints = [
            models.UniqueConstraint(fields=["owner", "reference"], name="uniq_owner_reference"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="amount_positive"),
            models.CheckConstraint(condition=Q(risk_score__isnull=True) | Q(risk_score__lte=100), name="risk_score_max_100"),
        ]
        indexes = [models.Index(fields=["owner", "-timestamp"]), models.Index(fields=["owner", "account_id"]), models.Index(fields=["owner", "risk_level"])]

    def __str__(self):
        return f"{self.reference} {self.amount} {self.currency}"

    @property
    def is_analysed(self):
        return self.analysed_at is not None


class FraudAlert(models.Model):
    SEVERITY = [("medium", "Medium"), ("high", "High")]
    STATUS = [("open", "Open"), ("acknowledged", "Being reviewed"), ("resolved", "Resolved")]
    RESOLUTIONS = [("confirmed_fraud", "Confirmed as fraud"), ("not_fraud", "Checked: genuine transaction"),
                   ("inconclusive", "Could not be determined"), ("auto_cleared", "Cleared automatically after re-analysis")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fraud_alerts")
    transaction = models.OneToOneField(Transaction, on_delete=models.CASCADE, related_name="alert")
    severity = models.CharField(max_length=8, choices=SEVERITY)
    status = models.CharField(max_length=14, choices=STATUS, default="open")
    resolution = models.CharField(max_length=16, choices=RESOLUTIONS, blank=True)
    title = models.CharField(max_length=200)
    reasons = models.JSONField(default=list, blank=True)
    recommended_action = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        permissions = [("manage_alerts", "Can acknowledge and resolve fraud alerts")]

    def __str__(self):
        return self.title


class AlertEvent(models.Model):
    alert = models.ForeignKey(FraudAlert, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=12)
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class DetectionSettings(models.Model):
    """Per-user overrides of the detection rules. Missing keys use the documented defaults."""
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="detection_settings")
    values = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
