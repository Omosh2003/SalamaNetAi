from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_migrate, post_save
from django.dispatch import receiver

from . import audit, roles
from .models import UserProfile

User = get_user_model()


@receiver(post_save, sender=User)
def new_user_defaults(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance)
        if not instance.is_superuser:
            instance.groups.add(Group.objects.get_or_create(name=roles.STANDARD)[0])


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    audit.record(request, "login", "user", user.pk, "Signed in", actor=user)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user:
        audit.record(request, "logout", "user", user.pk, "Signed out", actor=user)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    audit.record(request, "login_failed", "user", "", f"Failed sign-in for username '{str(credentials.get('username', ''))[:60]}'")


@receiver(post_migrate)
def refresh_roles(sender, **kwargs):
    from django.apps import apps
    from django.contrib.auth.management import create_permissions
    for cfg in apps.get_app_configs():
        create_permissions(cfg, verbosity=0)
    roles.ensure_roles()
    # Accounts that existed before roles were introduced become Standard Users.
    standard = Group.objects.get(name=roles.STANDARD)
    for u in User.objects.filter(groups__isnull=True, is_superuser=False):
        u.groups.add(standard)
    for u in User.objects.filter(profile__isnull=True):
        UserProfile.objects.get_or_create(user=u)
