from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def perm_required(perm):
    """Anonymous visitors are sent to the login page; signed-in users without the permission get the friendly 403 page."""
    def deco(view):
        @wraps(view)
        def wrapped(request, *a, **kw):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not request.user.has_perm(perm):
                raise PermissionDenied("Your role does not include this area. Ask an administrator if you need access.")
            return view(request, *a, **kw)
        return wrapped
    return deco
