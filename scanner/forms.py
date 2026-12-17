from urllib.parse import urlparse

from django import forms

from .models import Incident, MessageAnalysis
from .services import ALLOWED_EXTENSIONS, MAX_FILE_SIZE


class URLScanForm(forms.Form):
    url = forms.URLField(max_length=2048, assume_scheme="https", widget=forms.URLInput(attrs={
        "class": "form-control", "placeholder": "https://example.com/login", "autocomplete": "off",
        "spellcheck": "false", "inputmode": "url"}))

    def clean_url(self):
        value = self.cleaned_data["url"].strip()
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise forms.ValidationError("Enter a valid HTTP or HTTPS URL.")
        return value


class MessageScanForm(forms.Form):
    message_type = forms.ChoiceField(choices=MessageAnalysis.TYPES, widget=forms.Select(attrs={"class": "form-select"}))
    subject = forms.CharField(required=False, max_length=255, widget=forms.TextInput(attrs={
        "class": "form-control", "placeholder": "Email subject (optional)"}))
    content = forms.CharField(min_length=10, max_length=12000, widget=forms.Textarea(attrs={
        "class": "form-control", "rows": 9, "placeholder": "Paste the suspicious message or email here…"}))


class DocumentScanForm(forms.Form):
    file = forms.FileField(widget=forms.ClearableFileInput(attrs={
        "class": "visually-hidden", "accept": ",".join(sorted(ALLOWED_EXTENSIONS))}))

    def clean_file(self):
        f = self.cleaned_data["file"]
        if f.size > MAX_FILE_SIZE:
            raise forms.ValidationError("Maximum upload size is 10 MB.")
        return f


class IncidentForm(forms.ModelForm):
    class Meta:
        model = Incident
        fields = ["title", "description", "severity", "status"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Short summary of what happened"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 6,
                                                  "placeholder": "What happened, when, what was affected, and what you have done so far"}),
            "severity": forms.Select(attrs={"class": "form-select"}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }


class IncidentNoteForm(forms.Form):
    note = forms.CharField(max_length=500, widget=forms.TextInput(attrs={
        "class": "form-control", "placeholder": "Add a note to the incident history"}))
