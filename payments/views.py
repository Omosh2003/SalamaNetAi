
import json
import math
import logging
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .daraja import (
    DarajaError,
    initiate_stk_push,
    normalize_phone_number,
    query_stk_push,
)
from .forms import MpesaCheckoutForm
from .models import Payment, Plan, Subscription


logger = logging.getLogger(__name__)


@login_required
def payment_home(request):
    now = timezone.now()

    subscription = (
        Subscription.objects
        .filter(user=request.user)
        .select_related("plan")
        .order_by("-created_at")
        .first()
    )

    if (
        subscription
        and subscription.end_date
        and subscription.end_date <= now
        and subscription.status in ("TRIAL", "ACTIVE")
    ):
        subscription.status = "EXPIRED"
        subscription.save(update_fields=["status", "updated_at"])

    days_remaining = None

    if (
        subscription
        and subscription.end_date
        and subscription.end_date > now
        and subscription.status in ("TRIAL", "ACTIVE")
    ):
        seconds_remaining = (
            subscription.end_date - now
        ).total_seconds()
        days_remaining = math.ceil(seconds_remaining / 86400)

    payment_history = (
        Payment.objects
        .filter(user=request.user)
        .select_related("subscription")
        .order_by("-created_at")
    )

    available_plans = Plan.objects.filter(
        is_active=True
    ).order_by("sort_order", "monthly_price")

    context = {
        "page_title": "Payments & Billing",
        "subscription": subscription,
        "days_remaining": days_remaining,
        "payment_history": payment_history,
        "payment_count": payment_history.count(),
        "available_plans": available_plans,
        "current_time": now,
    }

    return render(request, "payments/home.html", context)


@login_required
def mpesa_checkout(request):
    """Collect checkout details and initiate a user-authorized STK Push."""

    if request.method == "POST":
        form = MpesaCheckoutForm(request.POST)

        if form.is_valid():
            plan = form.cleaned_data["plan"]
            billing_cycle = form.cleaned_data["billing_cycle"]
            phone_number = form.cleaned_data["phone_number"]

            amount = (
                plan.monthly_price
                if billing_cycle == "monthly"
                else plan.annual_price
            )

            if amount <= Decimal("0"):
                messages.error(
                    request,
                    "The selected plan has an invalid price."
                )
                return redirect("payments:home")

            if amount != amount.to_integral_value():
                messages.error(
                    request,
                    "The plan price must be a whole KSh amount."
                )
                return redirect("payments:home")

            existing_pending = Payment.objects.filter(
                user=request.user,
                payment_method="MPESA",
                status="PENDING",
            ).exists()

            if existing_pending:
                messages.warning(
                    request,
                    "You already have a pending M-Pesa payment. "
                    "Please wait for its status to be confirmed."
                )
                return redirect("payments:home")

            payment = Payment.objects.create(
                user=request.user,
                payment_method="MPESA",
                status="PENDING",
                amount=amount,
                currency="KES",
                metadata={
                    "plan_id": plan.pk,
                    "plan_name": plan.name,
                    "billing_cycle": billing_cycle,
                    "phone_number": phone_number,
                    "provider": "Safaricom Daraja",
                },
            )

            try:
                result = initiate_stk_push(
                    phone_number=phone_number,
                    amount=amount,
                    account_reference=f"SN{payment.pk}",
                    transaction_description="SalamaNet Plan",
                )

                payment.provider_reference = (
                    result["checkout_request_id"]
                )

                payment.metadata.update({
                    "merchant_request_id": (
                        result["merchant_request_id"]
                    ),
                    "checkout_request_id": (
                        result["checkout_request_id"]
                    ),
                    "phone_number": result["phone_number"],
                    "stk_response": result["response_description"],
                })

                payment.save(
                    update_fields=[
                        "provider_reference",
                        "metadata",
                        "updated_at",
                    ]
                )

                messages.success(
                    request,
                    "Your M-Pesa payment request has been sent. "
                    "Check your phone and enter your PIN only if "
                    "you wish to authorize the payment. Your "
                    "subscription activates after verification."
                )

            except DarajaError:
                logger.exception(
                    "M-Pesa STK Push could not be confirmed "
                    "for payment %s.",
                    payment.pk,
                )

                messages.warning(
                    request,
                    "We could not confirm the M-Pesa request status. "
                    "Your payment attempt remains pending. "
                    "Please do not retry until its status is checked."
                )

            return redirect("payments:home")

    else:
        initial_plan = request.GET.get("plan")
        initial_cycle = request.GET.get("cycle", "monthly")

        if initial_cycle not in ("monthly", "annual"):
            initial_cycle = "monthly"

        active_plan_ids = Plan.objects.filter(
            is_active=True
        ).values_list("pk", flat=True)

        if initial_plan and not active_plan_ids.filter(
            pk=initial_plan
        ).exists():
            initial_plan = None

        form = MpesaCheckoutForm(
            initial={
                "plan": initial_plan,
                "billing_cycle": initial_cycle,
            }
        )

    context = {
        "page_title": "M-Pesa Checkout",
        "form": form,
    }

    return render(request, "payments/checkout.html", context)


def _get_callback_metadata(callback):
    """Convert Daraja callback metadata items into a dictionary."""

    metadata = callback.get("CallbackMetadata") or {}
    items = metadata.get("Item") or []

    return {
        item.get("Name"): item.get("Value")
        for item in items
        if isinstance(item, dict) and item.get("Name")
    }


@csrf_exempt
def mpesa_callback(request):
    """
    Receive Safaricom's asynchronous STK callback.

    The callback is correlated with a locally stored payment.
    Daraja's independent STK query must also confirm success
    before a paid subscription is created.
    """

    if request.method != "POST":
        return JsonResponse(
            {"ResultCode": 1, "ResultDesc": "POST required"},
            status=405,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        logger.warning("Received an invalid M-Pesa callback body.")
        return JsonResponse(
            {"ResultCode": 1, "ResultDesc": "Invalid JSON"},
            status=400,
        )

    body = payload.get("Body") or {}
    callback = body.get("stkCallback") or {}

    checkout_request_id = callback.get("CheckoutRequestID")
    merchant_request_id = callback.get("MerchantRequestID")

    if not checkout_request_id:
        logger.warning("M-Pesa callback has no CheckoutRequestID.")
        return JsonResponse(
            {"ResultCode": 1, "ResultDesc": "Missing payment reference"},
            status=400,
        )

    payment = Payment.objects.filter(
        payment_method="MPESA",
        provider_reference=checkout_request_id,
    ).first()

    if not payment:
        logger.warning(
            "Received an M-Pesa callback for an unknown request."
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Accepted"}
        )

    if payment.status == "SUCCESSFUL":
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Already processed"}
        )

    callback_result_code = callback.get("ResultCode")
    callback_description = callback.get("ResultDesc", "")
    callback_metadata = _get_callback_metadata(callback)

    # Save the callback for reconciliation, but do not trust it alone.
    payment.metadata = payment.metadata or {}
    payment.metadata["callback_received"] = True
    payment.metadata["callback_result_code"] = callback_result_code
    payment.metadata["callback_result_description"] = (
        str(callback_description)[:500]
    )
    payment.metadata["callback_merchant_request_id"] = (
        merchant_request_id
    )
    payment.metadata["callback_metadata"] = callback_metadata
    payment.save(update_fields=["metadata", "updated_at"])

    # Independently ask Daraja for the transaction status.
    try:
        query_result = query_stk_push(checkout_request_id)
    except (DarajaError, ValueError):
        logger.exception(
            "Could not verify M-Pesa payment %s.",
            payment.pk,
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Received; verification pending"}
        )

    queried_checkout_id = query_result.get("CheckoutRequestID")
    queried_result_code = query_result.get("ResultCode")

    if queried_checkout_id != checkout_request_id:
        logger.error(
            "Daraja returned a mismatched checkout reference "
            "for payment %s.",
            payment.pk,
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    # A non-zero provider result means the transaction did not succeed.
    if queried_result_code is not None and str(queried_result_code) != "0":
        with transaction.atomic():
            locked_payment = Payment.objects.select_for_update().get(
                pk=payment.pk
            )

            if locked_payment.status == "PENDING":
                locked_payment.status = "FAILED"
                locked_payment.metadata["query_result_code"] = (
                    queried_result_code
                )
                locked_payment.metadata["query_result_description"] = (
                    str(query_result.get("ResultDesc", ""))[:500]
                )
                locked_payment.save(
                    update_fields=["status", "metadata", "updated_at"]
                )

        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Payment not successful"}
        )

    # No conclusive success from Daraja: leave the payment pending.
    if str(queried_result_code) != "0":
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    # Require a successful callback and the transaction details.
    if str(callback_result_code) != "0":
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    try:
        callback_amount = Decimal(
            str(callback_metadata.get("Amount"))
        )
        callback_phone = normalize_phone_number(
            callback_metadata.get("PhoneNumber")
        )
    except (InvalidOperation, TypeError, ValueError):
        logger.warning(
            "M-Pesa callback has invalid amount or phone "
            "for payment %s.",
            payment.pk,
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    expected_phone = payment.metadata.get("phone_number")

    try:
        expected_phone = normalize_phone_number(expected_phone)
    except (TypeError, ValueError):
        logger.error(
            "Stored phone number is invalid for payment %s.",
            payment.pk,
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    if (
        callback_amount != payment.amount
        or callback_phone != expected_phone
        or payment.currency != "KES"
    ):
        logger.error(
            "M-Pesa callback amount or phone mismatch "
            "for payment %s.",
            payment.pk,
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    receipt_number = callback_metadata.get("MpesaReceiptNumber")

    if not receipt_number:
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Verification pending"}
        )

    plan_id = payment.metadata.get("plan_id")
    billing_cycle = payment.metadata.get("billing_cycle")

    if billing_cycle not in ("monthly", "annual"):
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Invalid billing information"}
        )

    try:
        with transaction.atomic():
            locked_payment = Payment.objects.select_for_update().get(
                pk=payment.pk
            )

            # Idempotency: never create a second subscription.
            if locked_payment.status == "SUCCESSFUL":
                return JsonResponse(
                    {"ResultCode": 0, "ResultDesc": "Already processed"}
                )

            if locked_payment.status != "PENDING":
                return JsonResponse(
                    {"ResultCode": 0, "ResultDesc": "Payment not pending"}
                )

            plan = Plan.objects.get(pk=plan_id)

            duration_days = (
                30 if billing_cycle == "monthly" else 365
            )

            start_date = timezone.now()
            end_date = start_date + timedelta(days=duration_days)

            subscription = Subscription.objects.create(
                user=locked_payment.user,
                plan=plan,
                membership_type="PAID",
                status="ACTIVE",
                start_date=start_date,
                end_date=end_date,
            )

            locked_payment.subscription = subscription
            locked_payment.status = "SUCCESSFUL"
            locked_payment.transaction_reference = str(receipt_number)
            locked_payment.paid_at = start_date
            locked_payment.metadata["query_result_code"] = (
                queried_result_code
            )
            locked_payment.metadata["query_result_description"] = (
                str(query_result.get("ResultDesc", ""))[:500]
            )
            locked_payment.metadata["verified_amount"] = str(
                callback_amount
            )
            locked_payment.metadata["verified_phone"] = callback_phone

            locked_payment.save(
                update_fields=[
                    "subscription",
                    "status",
                    "transaction_reference",
                    "paid_at",
                    "metadata",
                    "updated_at",
                ]
            )

    except (Plan.DoesNotExist, Payment.DoesNotExist):
        logger.exception(
            "Could not complete verified M-Pesa payment %s.",
            payment.pk,
        )
        return JsonResponse(
            {"ResultCode": 0, "ResultDesc": "Payment requires review"}
        )

    logger.info(
        "Verified M-Pesa payment %s and activated subscription %s.",
        payment.pk,
        subscription.pk,
    )

    return JsonResponse(
        {"ResultCode": 0, "ResultDesc": "Accepted"}
    )
