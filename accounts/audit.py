from .models import AuditLog


def _ip(request):
    return request.META.get("REMOTE_ADDR") if request is not None else None


def record(request, action, target_type="", target_id="", detail="", actor=None):
    """Write one audit entry. Never raises: auditing must not break the user's action."""
    try:
        user = actor or (request.user if request is not None and request.user.is_authenticated else None)
        AuditLog.objects.create(
            actor=user, actor_name=(user.get_username() if user else "anonymous"), action=action,
            target_type=target_type, target_id=str(target_id or ""), detail=str(detail)[:500], ip_address=_ip(request))
    except Exception:  # pragma: no cover
        pass
