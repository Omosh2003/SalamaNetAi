
from django import forms

from .models import Plan
from .daraja import normalize_phone_number


class MpesaCheckoutForm(forms.Form):
    """Collect the plan, billing period and phone number for M-Pesa."""

    BILLING_CYCLE_CHOICES = [
        ("monthly", "Monthly"),
        ("annual", "Annually"),
    ]

    plan = forms.ModelChoiceField(
        queryset=Plan.objects.none(),
        empty_label="Select a subscription plan",
        label="Subscription Plan",
        widget=forms.Select(attrs={
            "class": "form-select",
        }),
    )

    billing_cycle = forms.ChoiceField(
        choices=BILLING_CYCLE_CHOICES,
        label="Billing Period",
        widget=forms.Select(attrs={
            "class": "form-select",
        }),
    )

    phone_number = forms.CharField(
        max_length=20,
        label="M-Pesa Phone Number",
        widget=forms.TextInput(attrs={
            "placeholder": "0712345678",
            "autocomplete": "tel",
            "class": "form-control",
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["plan"].queryset = Plan.objects.filter(
            is_active=True
        ).order_by("sort_order", "monthly_price")

    def clean_phone_number(self):
        phone_number = self.cleaned_data["phone_number"]

        try:
            return normalize_phone_number(phone_number)
        except ValueError as exc:
            raise forms.ValidationError(str(exc))

    def clean(self):
        cleaned_data = super().clean()

        plan = cleaned_data.get("plan")
        billing_cycle = cleaned_data.get("billing_cycle")

        if plan and billing_cycle:
            price = (
                plan.monthly_price
                if billing_cycle == "monthly"
                else plan.annual_price
            )

            if price <= 0:
                raise forms.ValidationError(
                    "The selected plan does not have a valid price."
                )

            if price != price.to_integral_value():
                raise forms.ValidationError(
                    "The selected plan price must be a whole KSh amount."
                )

        return cleaned_data
