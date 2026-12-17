
from django.conf import settings
from django.db import models


class Plan(models.Model):
    """Subscription plans offered by SalamaNet AI."""

    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)

    monthly_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )
    annual_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "monthly_price"]

    def __str__(self):
        return self.name


class Subscription(models.Model):
    """Tracks trials, founder access and paid subscriptions."""

    MEMBERSHIP_CHOICES = [
        ("TRIAL", "Free Trial"),
        ("FOUNDER", "Founding Member"),
        ("PAID", "Paid Member"),
    ]

    STATUS_CHOICES = [
        ("TRIAL", "Trial"),
        ("ACTIVE", "Active"),
        ("EXPIRED", "Expired"),
        ("CANCELLED", "Cancelled"),
        ("RESTRICTED", "Restricted"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="salamanet_subscriptions"
    )

    plan = models.ForeignKey(
        Plan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscriptions"
    )

    membership_type = models.CharField(
        max_length=20,
        choices=MEMBERSHIP_CHOICES,
        default="TRIAL"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="TRIAL"
    )

    start_date = models.DateTimeField()
    end_date = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["membership_type", "status"]),
            models.Index(fields=["end_date"]),
        ]

    def __str__(self):
        return f"{self.user} - {self.get_membership_type_display()}"


class Payment(models.Model):
    """Records customer payment attempts and confirmed transactions."""

    METHOD_CHOICES = [
        ("MPESA", "M-Pesa"),
        ("PAYPAL", "PayPal"),
        ("BANK", "Bank Transfer"),
    ]

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("SUCCESSFUL", "Successful"),
        ("FAILED", "Failed"),
        ("REVERSED", "Reversed"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="salamanet_payments"
    )

    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments"
    )

    payment_method = models.CharField(
        max_length=20,
        choices=METHOD_CHOICES
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING"
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    currency = models.CharField(max_length=3, default="KES")

    transaction_reference = models.CharField(
        max_length=150,
        blank=True
    )

    provider_reference = models.CharField(
        max_length=150,
        blank=True
    )

    paid_at = models.DateTimeField(null=True, blank=True)

    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["payment_method", "status"]),
            models.Index(fields=["transaction_reference"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["transaction_reference"],
                condition=(
                    models.Q(payment_method="MPESA")
                    & ~models.Q(transaction_reference="")
                ),
                name="uniq_mpesa_receipt_reference",
            ),
        ]

    def __str__(self):
        return (
            f"{self.user} - {self.payment_method} - "
            f"{self.amount} {self.currency}"
        )

