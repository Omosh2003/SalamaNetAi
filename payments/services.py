from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Subscription


TRIAL_DURATION_DAYS = 90


@transaction.atomic
def create_trial_for_user(user):
    """
    Give a newly registered ordinary user one 90-day introductory trial.
    Existing subscriptions are never overwritten.
    """

    if user.is_staff or user.is_superuser:
        return None

    if Subscription.objects.filter(user=user).exists():
        return None

    start_date = timezone.now()

    return Subscription.objects.create(
        user=user,
        membership_type="TRIAL",
        status="TRIAL",
        start_date=start_date,
        end_date=start_date + timedelta(days=TRIAL_DURATION_DAYS),
    )


@transaction.atomic
def grant_founder_access(user, duration_days, actor=None, request=None):
    """
    Grant or extend time-limited complimentary Founder access.
    """

    if not user.is_authenticated:
        raise ValueError("A valid registered user is required.")

    if isinstance(duration_days, bool) or not isinstance(duration_days, int):
        raise ValueError("Duration must be a whole number of days.")

    if duration_days < 1 or duration_days > 3650:
        raise ValueError("Founder duration must be between 1 and 3650 days.")

    now = timezone.now()

    founder = (
        Subscription.objects.select_for_update()
        .filter(
            user=user,
            membership_type="FOUNDER",
            status="ACTIVE",
        )
        .order_by("-created_at")
        .first()
    )

    if founder:
        base_date = (
            founder.end_date
            if founder.end_date and founder.end_date > now
            else now
        )
        founder.end_date = base_date + timedelta(days=duration_days)
        founder.save(update_fields=["end_date", "updated_at"])
        action = "FOUNDER_EXTENDED"
    else:
        latest = (
            Subscription.objects.select_for_update()
            .filter(user=user)
            .order_by("-created_at")
            .first()
        )

        if latest and latest.status == "ACTIVE":
            raise ValueError(
                "This user already has an active membership. "
                "Review it before granting Founder access."
            )

        founder = Subscription.objects.create(
            user=user,
            membership_type="FOUNDER",
            status="ACTIVE",
            start_date=now,
            end_date=now + timedelta(days=duration_days),
        )
        action = "FOUNDER_GRANTED"

    from accounts.audit import record

    record(
        request,
        action,
        target_type="Subscription",
        target_id=founder.pk,
        detail=(
            f"Founder access for {user.get_username()}; "
            f"duration added: {duration_days} days; "
            f"expiry: {founder.end_date.isoformat()}."
        ),
        actor=actor,
    )

    return founder


@transaction.atomic
def extend_founder_access(user, duration_days, actor=None, request=None):
    """
    Extend an existing active Founding Member subscription.
    """

    if isinstance(duration_days, bool) or not isinstance(duration_days, int):
        raise ValueError("Duration must be a whole number of days.")

    if duration_days < 1 or duration_days > 3650:
        raise ValueError("Duration must be between 1 and 3650 days.")

    now = timezone.now()

    founder = (
        Subscription.objects.select_for_update()
        .filter(
            user=user,
            membership_type="FOUNDER",
            status="ACTIVE",
        )
        .order_by("-created_at")
        .first()
    )

    if not founder:
        raise ValueError("No active Founding Member subscription was found.")

    base_date = (
        founder.end_date
        if founder.end_date and founder.end_date > now
        else now
    )

    founder.end_date = base_date + timedelta(days=duration_days)
    founder.save(update_fields=["end_date", "updated_at"])

    from accounts.audit import record

    record(
        request,
        "FOUNDER_EXTENDED",
        target_type="Subscription",
        target_id=founder.pk,
        detail=(
            f"Founder access extended for {user.get_username()}; "
            f"duration added: {duration_days} days; "
            f"new expiry: {founder.end_date.isoformat()}."
        ),
        actor=actor,
    )

    return founder


@transaction.atomic
def revoke_founder_access(user, actor=None, request=None):
    """
    Revoke active Founder access without deleting its history.
    """

    founder = (
        Subscription.objects.select_for_update()
        .filter(
            user=user,
            membership_type="FOUNDER",
            status="ACTIVE",
        )
        .order_by("-created_at")
        .first()
    )

    if not founder:
        raise ValueError("No active Founding Member subscription was found.")

    founder.status = "CANCELLED"
    founder.save(update_fields=["status", "updated_at"])

    from accounts.audit import record

    record(
        request,
        "FOUNDER_REVOKED",
        target_type="Subscription",
        target_id=founder.pk,
        detail=f"Founder access revoked for {user.get_username()}.",
        actor=actor,
    )

    return founder


def get_current_subscription(user):
    """Return the user's most recently created subscription."""

    if not user.is_authenticated:
        return None

    return (
        Subscription.objects
        .filter(user=user)
        .select_related("plan")
        .order_by("-created_at")
        .first()
    )


def has_premium_access(user):
    """Determine whether a user currently has premium platform access."""

    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    from accounts.roles import ADMIN, get_role

    if get_role(user) == ADMIN:
        return True

    subscription = get_current_subscription(user)

    if not subscription:
        return False

    now = timezone.now()

    if not subscription.end_date or subscription.end_date <= now:
        return False

    if (
        subscription.membership_type == "TRIAL"
        and subscription.status == "TRIAL"
    ):
        return True

    if (
        subscription.membership_type in ("FOUNDER", "PAID")
        and subscription.status == "ACTIVE"
    ):
        return True

    return False


def get_subscription_access_details(user):
    """Return subscription information for dashboards and access messages."""

    subscription = get_current_subscription(user)
    access = has_premium_access(user)

    if not subscription:
        return {
            "subscription": None,
            "has_access": access,
            "membership_type": None,
            "days_remaining": 0,
        }

    now = timezone.now()
    days_remaining = 0

    if subscription.end_date and subscription.end_date > now:
        seconds = (subscription.end_date - now).total_seconds()
        days_remaining = max(0, (int(seconds) + 86399) // 86400)

    return {
        "subscription": subscription,
        "has_access": access,
        "membership_type": subscription.membership_type,
        "days_remaining": days_remaining,
    }
