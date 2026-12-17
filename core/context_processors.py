from django.utils.dateparse import parse_datetime

from scanner.models import Incident

from . import stats


def shell(request):
    """Layout selection plus notification data for the authenticated app shell."""
    if not request.user.is_authenticated:
        return {"layout": "layouts/public.html"}
    items = stats.notifications(request.user)
    seen = parse_datetime(request.session.get("notif_seen_at", "") or "")
    unread = [n for n in items if not seen or n["when"] > seen]
    extra = {}
    if request.user.has_perm("transactions.view_fraudalert"):
        from transactions.models import FraudAlert
        from transactions.permissions import visible
        extra["open_alert_count"] = visible(FraudAlert.objects.all(), request.user).exclude(status="resolved").count()
    return {**extra, "layout": "layouts/app.html", "notifications": items, "notifications_unread": len(unread),
            "open_incident_count": Incident.objects.filter(user=request.user).exclude(status="resolved").count()}
