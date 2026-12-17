from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import AuditLog
from payments.models import Subscription
from payments.services import (
    grant_founder_access,
    extend_founder_access,
    revoke_founder_access,
    has_premium_access,
)


User = get_user_model()


class FounderAccessTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="founder_test_user",
            email="founder_test@example.com",
            password="TestPassword123!",
        )

        self.admin = User.objects.create_superuser(
            username="founder_test_admin",
            email="admin_test@example.com",
            password="TestPassword123!",
        )

    def test_grant_founder_access(self):
        subscription = grant_founder_access(
            self.user,
            180,
            actor=self.admin,
        )

        self.assertEqual(subscription.membership_type, "FOUNDER")
        self.assertEqual(subscription.status, "ACTIVE")
        self.assertTrue(has_premium_access(self.user))
        self.assertEqual(
            AuditLog.objects.filter(action="FOUNDER_GRANTED").count(),
            1,
        )

    def test_extend_founder_access(self):
        subscription = grant_founder_access(
            self.user,
            90,
            actor=self.admin,
        )

        original_end = subscription.end_date

        extended = extend_founder_access(
            self.user,
            30,
            actor=self.admin,
        )

        self.assertEqual(
            extended.end_date,
            original_end + timedelta(days=30),
        )

        self.assertEqual(
            AuditLog.objects.filter(action="FOUNDER_EXTENDED").count(),
            1,
        )

    def test_revoke_founder_access(self):
        grant_founder_access(
            self.user,
            90,
            actor=self.admin,
        )

        subscription = revoke_founder_access(
            self.user,
            actor=self.admin,
        )

        self.assertEqual(subscription.status, "CANCELLED")
        self.assertFalse(has_premium_access(self.user))

        self.assertEqual(
            AuditLog.objects.filter(action="FOUNDER_REVOKED").count(),
            1,
        )

    def test_invalid_founder_duration_is_rejected(self):
        for duration in [0, -1, 3651, True, 1.5]:
            with self.subTest(duration=duration):
                with self.assertRaises(ValueError):
                    grant_founder_access(self.user, duration)

    def test_active_paid_membership_cannot_be_overwritten(self):
        now = timezone.now()

        Subscription.objects.create(
            user=self.user,
            membership_type="PAID",
            status="ACTIVE",
            start_date=now,
            end_date=now + timedelta(days=30),
        )

        with self.assertRaises(ValueError):
            grant_founder_access(self.user, 90)

        self.assertEqual(
            Subscription.objects.filter(
                user=self.user,
                membership_type="FOUNDER",
            ).count(),
            0,
        )
