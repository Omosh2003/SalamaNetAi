"""The four roles. Each is a Django Group whose permissions are enforced by Django itself.

Administrator       everything, including user management and the audit log
Security Analyst    cybersecurity tools plus the shared incident queue
Financial Analyst   financial fraud tools (own transaction data)
Standard User       cybersecurity tools, own incidents, learning centre
"""
from django.contrib.auth.models import Group, Permission

ADMIN = "Administrator"
SECURITY = "Security Analyst"
FINANCE = "Financial Analyst"
STANDARD = "Standard User"
ROLES = [ADMIN, SECURITY, FINANCE, STANDARD]  # priority order

ROLE_HELP = {
    ADMIN: "Full access, including managing users, roles and the audit log.",
    SECURITY: "Cybersecurity tools plus a shared view of everyone's security incidents.",
    FINANCE: "Cybersecurity tools plus the financial fraud tools for their own transaction data.",
    STANDARD: "Cybersecurity tools, their own incidents and the learning centre.",
}

FINANCE_PERMS = [
    "transactions.view_transaction", "transactions.add_transaction", "transactions.change_transaction",
    "transactions.delete_transaction", "transactions.import_transactions", "transactions.view_fraudalert",
    "transactions.manage_alerts", "transactions.configure_detection", "transactions.view_importbatch",
]
ADMIN_EXTRA = [
    "accounts.manage_users", "accounts.view_auditlog", "transactions.view_all_transactions",
    "scanner.view_all_incidents", "scanner.delete_incident",
]
SECURITY_PERMS = ["scanner.view_all_incidents"]


def _perms(codes):
    out = []
    for code in codes:
        app, codename = code.split(".")
        p = Permission.objects.filter(content_type__app_label=app, codename=codename).first()
        if p:
            out.append(p)
    return out


def ensure_roles():
    """Create or refresh the four groups. Safe to run repeatedly (called after every migrate)."""
    groups = {name: Group.objects.get_or_create(name=name)[0] for name in ROLES}
    groups[STANDARD].permissions.set([])
    groups[SECURITY].permissions.set(_perms(SECURITY_PERMS))
    groups[FINANCE].permissions.set(_perms(FINANCE_PERMS))
    groups[ADMIN].permissions.set(_perms(FINANCE_PERMS + ADMIN_EXTRA))
    return groups


def get_role(user):
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return ADMIN
    names = set(user.groups.values_list("name", flat=True))
    for r in ROLES:
        if r in names:
            return r
    return STANDARD


def set_role(user, role):
    if role not in ROLES:
        raise ValueError("Unknown role")
    user.groups.remove(*Group.objects.filter(name__in=ROLES))
    user.groups.add(Group.objects.get_or_create(name=role)[0])


def active_admins():
    """Queryset of active users who hold the Administrator role."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    return get_user_model().objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(groups__name=ADMIN)).distinct()
