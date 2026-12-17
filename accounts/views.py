from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from core import stats

from . import audit, roles, services
from .decorators import perm_required
from .forms_api import SignUpForm
from .models import AuditLog, UserProfile

User = get_user_model()


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if not email:
            raise forms.ValidationError("Email is required so you can recover your account.")
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        audit.record(request, "register", "user", user.pk, "New account created", actor=user)
        messages.success(request, "Your account has been created. Welcome to SalamaNet AI.")
        return redirect("dashboard")
    return render(request, "registration/register.html", {"form": form})


class AuditedPasswordChange(PasswordChangeView):
    success_url = reverse_lazy("password_change_done")

    def form_valid(self, form):
        audit.record(self.request, "password_change", "user", self.request.user.pk, "Password changed")
        return super().form_valid(form)


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit.record(request, "profile_update", "user", request.user.pk, "Profile details updated")
        messages.success(request, "Profile saved.")
        return redirect("profile")
    return render(request, "accounts/profile.html", {"form": form, "s": stats.summary(request.user), "role": roles.get_role(request.user),
                                                     "role_help": roles.ROLE_HELP[roles.get_role(request.user)]})


@login_required
def account_settings(request):
    return render(request, "accounts/settings.html", {"s": stats.summary(request.user)})


@login_required
@require_POST
def delete_account(request):
    if not request.user.check_password(request.POST.get("password", "")):
        messages.error(request, "Your password was incorrect, so the account was not deleted.")
        return redirect("account_settings")
    user = request.user
    if user.is_active and roles.active_admins().filter(pk=user.pk).exists() and roles.active_admins().count() == 1:
        messages.error(request, "You are the only administrator. Give another person the Administrator role before deleting this account.")
        return redirect("account_settings")
    audit.record(request, "account_deleted", "user", user.pk, f"Account '{user.get_username()}' deleted by its owner")
    logout(request)
    user.delete()
    messages.success(request, "Your account and all of its analysis history were deleted.")
    return redirect("home")


@login_required
@require_POST
def onboarding_update(request):
    """Remember that the welcome tour was seen / the getting-started card was dismissed."""
    prof, _ = UserProfile.objects.get_or_create(user=request.user)
    what = request.POST.get("what")
    if what == "welcome":
        prof.welcome_seen = True
    elif what == "checklist":
        prof.checklist_dismissed = True
    else:
        return JsonResponse({"ok": False}, status=400)
    prof.save()
    return JsonResponse({"ok": True})


# ------------------------------------------------------------ administration
@perm_required("accounts.manage_users")
def users_list(request):
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    qs = User.objects.all().order_by("-date_joined").prefetch_related("groups")
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    if role in roles.ROLES:
        if role == roles.ADMIN:
            qs = qs.filter(Q(is_superuser=True) | Q(groups__name=roles.ADMIN)).distinct()
        else:
            qs = qs.filter(groups__name=role, is_superuser=False)
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    for u in page:
        u.role_name = roles.get_role(u)
    params = request.GET.copy(); params.pop("page", None)
    return render(request, "accounts/users.html", {"page_obj": page, "q": q, "role": role, "roles": roles.ROLES,
                                                   "role_help": roles.ROLE_HELP, "qs": params.urlencode(), "admins": roles.active_admins().count()})


@perm_required("accounts.manage_users")
@require_POST
def user_set_role(request, user_id):
    ok, msg = services.change_role(request, get_object_or_404(User, pk=user_id), request.POST.get("role", ""))
    (messages.success if ok else messages.error)(request, msg)
    return redirect(request.POST.get("next") or "users")


@perm_required("accounts.manage_users")
@require_POST
def user_toggle_active(request, user_id):
    ok, msg = services.toggle_active(request, get_object_or_404(User, pk=user_id))
    (messages.success if ok else messages.error)(request, msg)
    return redirect(request.POST.get("next") or "users")


@perm_required("accounts.view_auditlog")
def audit_log(request):
    q = request.GET.get("q", "").strip()
    action = request.GET.get("action", "")
    qs = AuditLog.objects.all()
    if q:
        qs = qs.filter(Q(actor_name__icontains=q) | Q(detail__icontains=q) | Q(target_id__icontains=q))
    if action:
        qs = qs.filter(action=action)
    actions = AuditLog.objects.order_by().values_list("action", flat=True).distinct()
    params = request.GET.copy(); params.pop("page", None)
    return render(request, "accounts/audit_log.html", {"page_obj": Paginator(qs, 25).get_page(request.GET.get("page")), "q": q, "action": action,
                                                       "actions": sorted(actions), "qs": params.urlencode()})
