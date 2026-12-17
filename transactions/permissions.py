from rest_framework.permissions import BasePermission


class HasPerm(BasePermission):
    """Use as HasPerm('transactions.view_transaction') via the `perm` class attribute on a view,
    or `perms_by_method` for different permissions per HTTP method."""
    message = "Your role does not include access to the financial fraud tools. Ask an administrator."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        by_method = getattr(view, "perms_by_method", None)
        perm = by_method.get(request.method) if by_method else getattr(view, "perm", None)
        return bool(perm) and request.user.has_perm(perm)


def visible(qs, user, owner_field="owner"):
    """Own records only, unless the user holds the 'view all transactions' permission."""
    return qs if user.has_perm("transactions.view_all_transactions") else qs.filter(**{owner_field: user})


def mine(qs, user, owner_field="owner"):
    return qs.filter(**{owner_field: user})
