import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from payments.models import Payment, Plan, Subscription


User = get_user_model()


class MpesaCallbackTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="mpesa_test_user",
            email="mpesa_test@example.com",
            password="TestPassword123!",
        )

        self.plan = Plan.objects.create(
            name="SalamaNet Starter",
            slug="salamanet-starter-test",
            description="Test subscription plan",
            monthly_price=Decimal("650.00"),
            annual_price=Decimal("6500.00"),
            is_active=True,
        )

        self.payment = Payment.objects.create(
            user=self.user,
            payment_method="MPESA",
            status="PENDING",
            amount=Decimal("650.00"),
            currency="KES",
            provider_reference="ws_CO_TEST_123",
            metadata={
                "plan_id": self.plan.pk,
                "plan_name": self.plan.name,
                "billing_cycle": "monthly",
                "phone_number": "254712345678",
                "checkout_request_id": "ws_CO_TEST_123",
                "merchant_request_id": "MR_TEST_123",
            },
        )

        self.callback_url = reverse("payments:mpesa_callback")

        self.payload = {
            "Body": {
                "stkCallback": {
                    "MerchantRequestID": "MR_TEST_123",
                    "CheckoutRequestID": "ws_CO_TEST_123",
                    "ResultCode": 0,
                    "ResultDesc": (
                        "The service request is processed successfully."
                    ),
                    "CallbackMetadata": {
                        "Item": [
                            {"Name": "Amount", "Value": 650},
                            {
                                "Name": "MpesaReceiptNumber",
                                "Value": "QHX123TEST",
                            },
                            {
                                "Name": "PhoneNumber",
                                "Value": 254712345678,
                            },
                        ]
                    },
                }
            }
        }

        self.verified_query_result = {
            "CheckoutRequestID": "ws_CO_TEST_123",
            "ResultCode": 0,
            "ResultDesc": (
                "The service request is processed successfully."
            ),
        }

    def send_callback(self, payload=None):
        return self.client.post(
            self.callback_url,
            data=json.dumps(payload or self.payload),
            content_type="application/json",
        )

    @patch("payments.views.query_stk_push")
    def test_verified_callback_activates_paid_subscription(
        self, mock_query
    ):
        mock_query.return_value = self.verified_query_result

        response = self.send_callback()

        self.payment.refresh_from_db()

        self.assertEqual(self.payment.status, "SUCCESSFUL")
        self.assertEqual(self.payment.transaction_reference, "QHX123TEST")
        self.assertIsNotNone(self.payment.paid_at)
        self.assertIsNotNone(self.payment.subscription)

        subscription = self.payment.subscription

        self.assertEqual(subscription.user, self.user)
        self.assertEqual(subscription.plan, self.plan)
        self.assertEqual(subscription.membership_type, "PAID")
        self.assertEqual(subscription.status, "ACTIVE")
        self.assertEqual(
            subscription.end_date - subscription.start_date,
            timedelta(days=30),
        )

        self.assertEqual(
            Subscription.objects.filter(user=self.user, membership_type="PAID").count(),
            1,
        )
        self.assertEqual(response.status_code, 200)

    @patch("payments.views.query_stk_push")
    def test_duplicate_callback_does_not_create_another_subscription(
        self, mock_query
    ):
        mock_query.return_value = self.verified_query_result

        self.send_callback()
        self.send_callback()

        self.payment.refresh_from_db()

        self.assertEqual(self.payment.status, "SUCCESSFUL")
        self.assertEqual(
            Subscription.objects.filter(user=self.user, membership_type="PAID").count(),
            1,
        )
        self.assertEqual(mock_query.call_count, 1)

    @patch("payments.views.query_stk_push")
    def test_amount_mismatch_does_not_activate_subscription(
        self, mock_query
    ):
        mock_query.return_value = self.verified_query_result

        payload = json.loads(json.dumps(self.payload))
        payload["Body"]["stkCallback"]["CallbackMetadata"]["Item"][0][
            "Value"
        ] = 500

        self.send_callback(payload)

        self.payment.refresh_from_db()

        self.assertEqual(self.payment.status, "PENDING")
        self.assertIsNone(self.payment.subscription)
        self.assertEqual(
            Subscription.objects.filter(user=self.user, membership_type="PAID").count(),
            0,
        )

    @patch("payments.views.query_stk_push")
    def test_wrong_phone_number_does_not_activate_subscription(
        self, mock_query
    ):
        mock_query.return_value = self.verified_query_result

        payload = json.loads(json.dumps(self.payload))
        payload["Body"]["stkCallback"]["CallbackMetadata"]["Item"][2][
            "Value"
        ] = 254700000000

        self.send_callback(payload)

        self.payment.refresh_from_db()

        self.assertEqual(self.payment.status, "PENDING")
        self.assertIsNone(self.payment.subscription)
        self.assertEqual(
            Subscription.objects.filter(user=self.user, membership_type="PAID").count(),
            0,
        )

    @patch("payments.views.query_stk_push")
    def test_failed_daraja_query_marks_payment_failed(
        self, mock_query
    ):
        mock_query.return_value = {
            "CheckoutRequestID": "ws_CO_TEST_123",
            "ResultCode": 1032,
            "ResultDesc": "Request cancelled by user.",
        }

        self.send_callback()

        self.payment.refresh_from_db()

        self.assertEqual(self.payment.status, "FAILED")
        self.assertIsNone(self.payment.subscription)
        self.assertEqual(
            Subscription.objects.filter(user=self.user, membership_type="PAID").count(),
            0,
        )

    @patch("payments.views.query_stk_push")
    def test_query_error_leaves_payment_pending(
        self, mock_query
    ):
        mock_query.side_effect = ValueError(
            "Unable to verify payment with Daraja."
        )

        self.send_callback()

        self.payment.refresh_from_db()

        self.assertEqual(self.payment.status, "PENDING")
        self.assertIsNone(self.payment.subscription)
        self.assertEqual(
            Subscription.objects.filter(user=self.user, membership_type="PAID").count(),
            0,
        )

