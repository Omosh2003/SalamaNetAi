from django import template

register = template.Library()


@register.filter
def bs(field):
    """Render a form field with the right Bootstrap control class and an invalid state."""
    widget = field.field.widget
    name = widget.__class__.__name__
    if name in {"Select", "SelectMultiple"}:
        base = "form-select"
    elif name in {"CheckboxInput"}:
        base = "form-check-input"
    else:
        base = "form-control"
    existing = widget.attrs.get("class", "")
    classes = f"{existing} {base}".strip() if base not in existing else existing
    if field.errors:
        classes += " is-invalid"
    attrs = {"class": classes}
    if field.errors:
        attrs["aria-invalid"] = "true"
    return field.as_widget(attrs=attrs)


@register.filter
def level_icon(level):
    return {"critical": "bi-x-octagon-fill", "high": "bi-exclamation-triangle-fill", "medium": "bi-exclamation-circle-fill",
            "low": "bi-info-circle-fill", "none": "bi-check-circle", "unknown": "bi-question-circle-fill"}.get(level, "bi-circle")


@register.filter
def get_item(mapping, key):
    return mapping.get(key, 0)


@register.inclusion_tag("partials/_steps.html")
def steps_bar(labels, current):
    """labels is a '|' separated string, current is the 1-based number of the step the person is on."""
    names = labels.split("|")
    return {"steps": [{"label": n, "state": "done" if i + 1 < int(current) else ("now" if i + 1 == int(current) else "")} for i, n in enumerate(names)]}


@register.simple_tag
def help_tip(text):
    """A small (?) button that explains a technical word in plain language (hover, focus or tap)."""
    from django.utils.html import format_html
    return format_html('<button type="button" class="help-tip" data-bs-toggle="tooltip" data-bs-title="{}" aria-label="Help: {}">?</button>', text, text)
