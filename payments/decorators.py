from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect

from .services import has_premium_access


def premium_required(view):
    """
    Require an authenticated user with an active SalamaNet AI membership.

    Users without premium access retain access to their account
    and are redirected to Payments & Billing.
    """

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        if not has_premium_access(request.user):
            messages.warning(
                request,
                "Your free trial or subscription has expired. "
                "Choose a subscription plan to restore premium access."
            )
            return redirect("payments:home")

        return view(request, *args, **kwargs)

    return wrapped
