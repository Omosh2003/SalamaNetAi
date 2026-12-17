from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """Per-user settings that are not part of Django's User model."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    welcome_seen = models.BooleanField(default=False, help_text="The first-time welcome tour has been shown.")
    checklist_dismissed = models.BooleanField(default=False, help_text="The 'getting started' card was dismissed.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("manage_users", "Can manage users, roles and account status")]

    def __str__(self):
        return f"Profile of {self.user}"


class AuditLog(models.Model):
    """Append-only record of security-relevant actions. Rows are never edited by the app."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries")
    actor_name = models.CharField(max_length=150, blank=True, help_text="Kept even if the account is later deleted.")
    action = models.CharField(max_length=50, db_index=True)
    target_type = models.CharField(max_length=50, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    detail = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor_name} {self.action}"
