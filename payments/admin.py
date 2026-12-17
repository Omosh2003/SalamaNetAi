from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import path, reverse

from .models import Plan, Subscription, Payment
from .services import (
    grant_founder_access,
    extend_founder_access,
    revoke_founder_access,
)


User = get_user_model()


class FounderManagementForm(forms.Form):
    ACTION_CHOICES = [
        ("grant", "Grant Founder access"),
        ("extend", "Extend Founder access"),
        ("revoke", "Revoke Founder access"),
    ]

    user = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label="Select user",
    )

    action = forms.ChoiceField(
        choices=ACTION_CHOICES,
        label="Founder management action",
    )

    duration_days = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=3650,
        initial=90,
        label="Duration in days",
        help_text="Required for granting or extending access. Maximum 3650 days.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = (
            User.objects.filter(is_active=True).order_by("username")
        )

    def clean(self):
        cleaned_data = super().clean()
        action = cleaned_data.get("action")
        duration = cleaned_data.get("duration_days")

        if action in ("grant", "extend") and duration is None:
            self.add_error(
                "duration_days",
                "Enter the number of days for this operation.",
            )

        return cleaned_data


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "monthly_price",
        "annual_price",
        "is_active",
        "sort_order",
    )
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("sort_order",)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "membership_type",
        "status",
        "plan",
        "start_date",
        "end_date",
    )
    list_filter = ("membership_type", "status", "plan")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "start_date"

    change_list_template = (
        "admin/payments/subscription/change_list.html"
    )

    def get_urls(self):
        urls = super().get_urls()

        custom_urls = [
            path(
                "founder-management/",
                self.admin_site.admin_view(
                    self.founder_management_view
                ),
                name="payments_subscription_founder",
            ),
        ]

        return custom_urls + urls

    def founder_management_view(self, request):
        if not request.user.has_perm("payments.change_subscription"):
            raise PermissionDenied

        if request.method == "POST":
            form = FounderManagementForm(request.POST)

            if form.is_valid():
                user = form.cleaned_data["user"]
                action = form.cleaned_data["action"]
                duration = form.cleaned_data["duration_days"]

                try:
                    if action == "grant":
                        subscription = grant_founder_access(
                            user,
                            duration,
                            actor=request.user,
                            request=request,
                        )
                        message = (
                            f"Founder access granted or extended for "
                            f"{user.username}. Expiry: "
                            f"{subscription.end_date:%d %b %Y}."
                        )

                    elif action == "extend":
                        subscription = extend_founder_access(
                            user,
                            duration,
                            actor=request.user,
                            request=request,
                        )
                        message = (
                            f"Founder access extended for "
                            f"{user.username}. New expiry: "
                            f"{subscription.end_date:%d %b %Y}."
                        )

                    else:
                        revoke_founder_access(
                            user,
                            actor=request.user,
                            request=request,
                        )
                        message = (
                            f"Founder access revoked for "
                            f"{user.username}."
                        )

                    self.message_user(
                        request,
                        message,
                        level=messages.SUCCESS,
                    )

                    return redirect(
                        reverse("admin:payments_subscription_changelist")
                    )

                except ValueError as error:
                    form.add_error(None, str(error))

        else:
            form = FounderManagementForm()

        context = {
            **self.admin_site.each_context(request),
            "title": "Founder Membership Management",
            "form": form,
            "opts": self.model._meta,
        }

        return render(
            request,
            "admin/payments/subscription/founder_management.html",
            context,
        )


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "payment_method",
        "amount",
        "currency",
        "status",
        "transaction_reference",
        "created_at",
    )
    list_filter = ("payment_method", "status", "currency")
    search_fields = (
        "user__username",
        "user__email",
        "transaction_reference",
        "provider_reference",
    )
    readonly_fields = ("created_at", "updated_at", "paid_at")
    date_hierarchy = "created_at"
