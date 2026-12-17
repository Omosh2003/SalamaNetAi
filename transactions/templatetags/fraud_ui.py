from django import template

register = template.Library()
LEVELS = {"normal": ("none", "Normal", "bi-check-circle"), "suspicious": ("medium", "Suspicious", "bi-exclamation-triangle"),
          "high_risk": ("high", "High risk", "bi-exclamation-octagon"), "": ("unknown", "Not analysed yet", "bi-question-circle")}


@register.inclusion_tag("transactions/_level.html")
def tx_level(level):
    css, label, icon = LEVELS.get(level or "", LEVELS[""])
    return {"css": css, "label": label, "icon": icon}


@register.simple_tag
def sort_link(params, field, current):
    """Query string that sorts by `field`; clicking the current column flips the direction."""
    p = params.copy(); p.pop("page", None)
    if current == field:
        p["ordering"] = "-" + field
    elif current == "-" + field:
        p["ordering"] = field
    else:
        p["ordering"] = ("-" + field) if field in ("timestamp", "amount", "risk_score") else field
    return p.urlencode()


@register.filter
def sort_mark(current, field):
    return "▲" if current == field else ("▼" if current == "-" + field else "")
