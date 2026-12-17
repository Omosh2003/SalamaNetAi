"""Filtering/sorting shared by the web pages and the REST API (one set of rules, so they never disagree)."""
from django.db.models import Q

SORTABLE = {"timestamp", "amount", "risk_score", "reference", "account_id", "created_at"}
FILTERS = ("risk_level", "status", "tx_type", "channel", "currency", "account_id")


def apply_filters(qs, p):
    """p is any mapping with .get (QueryDict or dict)."""
    if p.get("q"):
        q = p["q"].strip()
        qs = qs.filter(Q(reference__icontains=q) | Q(account_id__icontains=q) | Q(counterparty__icontains=q) | Q(location__icontains=q))
    for f in FILTERS:
        if p.get(f):
            qs = qs.filter(**{f: p[f]})
    try:
        if p.get("date_from"):
            qs = qs.filter(timestamp__date__gte=p["date_from"])
        if p.get("date_to"):
            qs = qs.filter(timestamp__date__lte=p["date_to"])
        if p.get("min_amount"):
            qs = qs.filter(amount__gte=p["min_amount"])
        if p.get("max_amount"):
            qs = qs.filter(amount__lte=p["max_amount"])
    except Exception:  # malformed dates/amounts are ignored, not a server error
        pass
    order = p.get("ordering") or "-timestamp"
    if order.lstrip("-") in SORTABLE:
        qs = qs.order_by(order, "-id")
    else:
        qs = qs.order_by("-timestamp", "-id")
    return qs
