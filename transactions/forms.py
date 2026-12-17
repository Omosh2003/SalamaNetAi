from datetime import timedelta
from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Transaction
from .services import detection

CTRL = {"class": "form-control"}
SEL = {"class": "form-select"}


class TransactionForm(forms.ModelForm):
    timestamp = forms.DateTimeField(label="Date and time", input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"],
                                    widget=forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                                    help_text="When the transaction happened (your local time).")

    class Meta:
        model = Transaction
        fields = ["reference", "account_id", "amount", "currency", "tx_type", "timestamp", "status", "counterparty", "location", "channel"]
        widgets = {
            "reference": forms.TextInput(attrs={**CTRL, "placeholder": "e.g. RCP-20261201-001"}),
            "account_id": forms.TextInput(attrs={**CTRL, "placeholder": "Account number or phone number"}),
            "amount": forms.NumberInput(attrs={**CTRL, "step": "0.01", "min": "0.01", "inputmode": "decimal"}),
            "currency": forms.TextInput(attrs={**CTRL, "maxlength": 3, "style": "text-transform:uppercase"}),
            "tx_type": forms.Select(attrs=SEL), "status": forms.Select(attrs=SEL), "channel": forms.Select(attrs=SEL),
            "counterparty": forms.TextInput(attrs={**CTRL, "placeholder": "Who was paid, or who paid"}),
            "location": forms.TextInput(attrs={**CTRL, "placeholder": "Town or place"}),
        }
        help_texts = {
            "reference": "A unique code for this transaction, such as a receipt number. It cannot be reused.",
            "account_id": "Who the money belongs to. Transactions with the same value are compared with each other.",
            "amount": "Must be more than zero.", "currency": "A 3-letter code such as KES.",
        }

    def __init__(self, *a, owner=None, **kw):
        super().__init__(*a, **kw)
        self.owner = owner
        if not self.instance.pk:
            self.fields["currency"].initial = "KES"
            self.fields["timestamp"].initial = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        elif self.instance.timestamp:
            self.initial["timestamp"] = timezone.localtime(self.instance.timestamp).strftime("%Y-%m-%dT%H:%M")

    def clean_reference(self):
        ref = self.cleaned_data["reference"].strip()
        qs = Transaction.objects.filter(owner=self.owner, reference__iexact=ref)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("You already have a transaction with this reference.")
        return ref

    def clean_currency(self):
        return self.cleaned_data["currency"].strip().upper()

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a is not None and a >= Decimal("1000000000000"):
            raise forms.ValidationError("That amount is unrealistically large.")
        return a

    def clean_timestamp(self):
        t = self.cleaned_data["timestamp"]
        if t > timezone.now() + timedelta(days=1):
            raise forms.ValidationError("The date is in the future.")
        return t


class UploadForm(forms.Form):
    file = forms.FileField(label="Transaction file", widget=forms.ClearableFileInput(attrs={"class": "visually-hidden", "accept": ".csv,.xlsx"}))


# Plain-English labels and help for every detection setting.  (key, label, help, kind, group)
SETTING_META = [
    ("suspicious_at", "Suspicious from this score", "Transactions scoring at least this are marked Suspicious and get an alert.", "int", "Alert levels"),
    ("high_risk_at", "High risk from this score", "At least this and the alert is High risk. Must be higher than the Suspicious score.", "int", "Alert levels"),
    ("large_amount", "Always-review amount", "Any single transaction at or above this amount earns warning points.", "float", "Big amounts"),
    ("large_currency", "Currency for that amount", "The currency the always-review amount is in, such as KES.", "str", "Big amounts"),
    ("z_threshold", "How unusual an amount must be", "Higher means fewer alerts. 3.5 is a common starting point for 'far above this account's normal'.", "float", "Big amounts"),
    ("min_history", "History needed per account", "An account needs at least this many transactions before we compare against its usual pattern.", "int", "Big amounts"),
    ("rapid_count", "Many-in-a-row: how many", "This many transactions by one account within the window below counts as a rapid sequence.", "int", "Speed"),
    ("rapid_window_minutes", "Many-in-a-row: minutes", "The length of the window, in minutes.", "int", "Speed"),
    ("repeat_count", "Repeated payment: how many", "The same amount to the same recipient this many times within the window.", "int", "Speed"),
    ("repeat_window_minutes", "Repeated payment: minutes", "The length of the window, in minutes.", "int", "Speed"),
    ("night_start", "Night starts at (hour)", "0 to 23. Transactions from this hour are treated as night-time.", "int", "Time and place"),
    ("night_end", "Night ends at (hour)", "0 to 23. Night-time stops at this hour.", "int", "Time and place"),
    ("location_window_hours", "Place change: hours", "Two different places within this many hours is flagged. We compare place names only, not distances.", "int", "Time and place"),
]
META = {k: (label, help_, kind, group) for k, label, help_, kind, group in SETTING_META}


class DetectionSettingsForm(forms.Form):
    def __init__(self, *a, current=None, **kw):
        super().__init__(*a, **kw)
        current = current or detection.DEFAULTS
        for key, label, help_, kind, _g in SETTING_META:
            default = detection.DEFAULTS[key]
            if kind == "str":
                f = forms.CharField(label=label, max_length=3, help_text=f"{help_} Default: {default}.", widget=forms.TextInput(attrs=CTRL))
            elif kind == "int":
                f = forms.IntegerField(label=label, min_value=0, max_value=100000, help_text=f"{help_} Default: {default}.", widget=forms.NumberInput(attrs=CTRL))
            else:
                f = forms.FloatField(label=label, min_value=0, help_text=f"{help_} Default: {default:g}.", widget=forms.NumberInput(attrs={**CTRL, "step": "any"}))
            f.initial = current.get(key, default)
            self.fields[key] = f

    def clean(self):
        d = super().clean()
        if d.get("suspicious_at") is not None and d.get("high_risk_at") is not None and d["suspicious_at"] >= d["high_risk_at"]:
            self.add_error("high_risk_at", "This must be higher than the Suspicious score.")
        for k in ("night_start", "night_end"):
            if d.get(k) is not None and d[k] > 23:
                self.add_error(k, "Enter an hour from 0 to 23.")
        if d.get("large_currency"):
            d["large_currency"] = d["large_currency"].upper()
        return d

    def groups(self):
        out = {}
        for key, *_rest, group in SETTING_META:
            out.setdefault(group, []).append(self[key])
        return out
