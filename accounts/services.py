"""User-management actions shared by the web pages and the REST API (one set of safety rules)."""
from django.contrib.auth import get_user_model

from . import audit, roles

User = get_user_model()


def _last_admin(user):
    admins = roles.active_admins()
    return admins.filter(pk=user.pk).exists() and admins.count() == 1


def change_role(request, target, new_role):
    """Returns (ok, message). Enforces: valid role, not yourself, not a superuser, never remove the last admin."""
    if new_role not in roles.ROLES:
        return False, "Choose one of the four roles."
    if target.pk == request.user.pk:
        return False, "You cannot change your own role. Ask another administrator."
    if target.is_superuser:
        return False, "This account is a Django superuser and is always an administrator."
    if new_role != roles.ADMIN and _last_admin(target):
        return False, "At least one active administrator must remain."
    old = roles.get_role(target)
    roles.set_role(target, new_role)
    audit.record(request, "role_change", "user", target.pk, f"{target.get_username()}: {old} to {new_role}")
    return True, f"{target.get_username()} is now a {new_role}."


def toggle_active(request, target):
    if target.pk == request.user.pk:
        return False, "You cannot deactivate your own account."
    if target.is_active and _last_admin(target):
        return False, "At least one active administrator must remain."
    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])
    audit.record(request, "user_activated" if target.is_active else "user_deactivated", "user", target.pk, target.get_username())
    return True, f"{target.get_username()} was {'reactivated' if target.is_active else 'deactivated and can no longer log in'}."
