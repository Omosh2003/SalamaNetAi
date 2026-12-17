
import base64
import logging
from datetime import datetime

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone


logger = logging.getLogger(__name__)


class DarajaError(Exception):
    """Raised when a Daraja API operation fails."""


def validate_daraja_credentials():
    """Validate the credentials required to communicate with Daraja."""

    required_settings = {
        "MPESA_CONSUMER_KEY": settings.MPESA_CONSUMER_KEY,
        "MPESA_CONSUMER_SECRET": settings.MPESA_CONSUMER_SECRET,
        "MPESA_SHORTCODE": settings.MPESA_SHORTCODE,
        "MPESA_PASSKEY": settings.MPESA_PASSKEY,
    }

    missing = [
        name for name, value in required_settings.items()
        if not value or not value.strip()
    ]

    if missing:
        raise ImproperlyConfigured(
            "Missing Daraja configuration: " + ", ".join(missing)
        )


def validate_daraja_configuration():
    """Validate credentials and the public HTTPS callback URL."""

    validate_daraja_credentials()

    callback_url = settings.MPESA_CALLBACK_URL

    if not callback_url:
        raise ImproperlyConfigured(
            "Configure MPESA_CALLBACK_URL with a public HTTPS URL."
        )

    if "your-public-https-domain" in callback_url:
        raise ImproperlyConfigured(
            "Replace the placeholder M-Pesa callback URL "
            "with your public HTTPS callback URL."
        )

    if not callback_url.startswith("https://"):
        raise ImproperlyConfigured(
            "The M-Pesa callback URL must use HTTPS."
        )


def get_access_token():
    """Obtain a Daraja OAuth access token."""

    validate_daraja_credentials()

    url = (
        f"{settings.MPESA_BASE_URL}"
        "/oauth/v1/generate?grant_type=client_credentials"
    )

    try:
        response = requests.get(
            url,
            auth=(
                settings.MPESA_CONSUMER_KEY,
                settings.MPESA_CONSUMER_SECRET,
            ),
            timeout=settings.MPESA_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

    except requests.RequestException as exc:
        logger.exception("Daraja OAuth request failed.")
        raise DarajaError(
            "Unable to authenticate with M-Pesa."
        ) from exc

    except ValueError as exc:
        raise DarajaError(
            "M-Pesa returned an invalid authentication response."
        ) from exc

    access_token = data.get("access_token")

    if not access_token:
        raise DarajaError(
            "M-Pesa did not return an access token."
        )

    return access_token


def normalize_phone_number(phone_number):
    """Convert a Kenyan mobile number to 2547XXXXXXXX format."""

    phone = "".join(
        character for character in str(phone_number)
        if character.isdigit()
    )

    if phone.startswith("0"):
        phone = "254" + phone[1:]
    elif phone.startswith("7") or phone.startswith("1"):
        phone = "254" + phone

    if (
        len(phone) != 12
        or not phone.startswith("254")
        or phone[3] not in ("1", "7")
    ):
        raise ValueError(
            "Enter a valid Kenyan mobile number, "
            "for example 0712345678 or 254712345678."
        )

    return phone


def generate_stk_password(timestamp):
    """Generate the Base64 password required by Daraja."""

    raw_password = (
        f"{settings.MPESA_SHORTCODE}"
        f"{settings.MPESA_PASSKEY}"
        f"{timestamp}"
    )

    return base64.b64encode(
        raw_password.encode("utf-8")
    ).decode("utf-8")


def initiate_stk_push(
    phone_number,
    amount,
    account_reference,
    transaction_description,
):
    """Send an STK Push request to M-Pesa Daraja."""

    validate_daraja_configuration()

    phone = normalize_phone_number(phone_number)

    if isinstance(amount, bool) or int(amount) != amount or amount <= 0:
        raise ValueError(
            "The M-Pesa amount must be a positive whole number."
        )

    timestamp = timezone.localtime().strftime("%Y%m%d%H%M%S")
    password = generate_stk_password(timestamp)

    payload = {
        "BusinessShortCode": settings.MPESA_SHORTCODE,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": settings.MPESA_TRANSACTION_TYPE,
        "Amount": int(amount),
        "PartyA": phone,
        "PartyB": settings.MPESA_SHORTCODE,
        "PhoneNumber": phone,
        "CallBackURL": settings.MPESA_CALLBACK_URL,
        "AccountReference": str(account_reference)[:12],
        "TransactionDesc": str(transaction_description)[:13],
    }

    access_token = get_access_token()

    url = (
        f"{settings.MPESA_BASE_URL}"
        "/mpesa/stkpush/v1/processrequest"
    )

    try:
        response = requests.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            timeout=settings.MPESA_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

    except requests.Timeout as exc:
        logger.warning(
            "Daraja STK request timed out. Provider acceptance is unknown."
        )
        raise DarajaError(
            "The payment request timed out. Check its status before retrying."
        ) from exc

    except requests.RequestException as exc:
        logger.exception("Daraja STK request failed.")
        raise DarajaError(
            "Unable to initiate the M-Pesa payment request."
        ) from exc

    except ValueError as exc:
        raise DarajaError(
            "M-Pesa returned an invalid STK response."
        ) from exc

    if data.get("ResponseCode") != "0":
        raise DarajaError(
            data.get("ResponseDescription")
            or "M-Pesa did not accept the payment request."
        )

    checkout_request_id = data.get("CheckoutRequestID")
    merchant_request_id = data.get("MerchantRequestID")

    if not checkout_request_id or not merchant_request_id:
        raise DarajaError(
            "M-Pesa returned an incomplete payment reference."
        )

    return {
        "checkout_request_id": checkout_request_id,
        "merchant_request_id": merchant_request_id,
        "response_description": data.get("ResponseDescription", ""),
        "customer_message": data.get("CustomerMessage", ""),
        "phone_number": phone,
        "amount": int(amount),
        "timestamp": datetime.strptime(
            timestamp, "%Y%m%d%H%M%S"
        ),
    }


def query_stk_push(checkout_request_id):
    """
    Ask Daraja for the status of an existing STK Push request.

    A successful HTTP response does not itself mean that the
    customer paid. The caller must inspect ResultCode and verify
    the returned transaction against the stored payment.
    """

    validate_daraja_credentials()

    if not checkout_request_id:
        raise ValueError("A CheckoutRequestID is required.")

    timestamp = timezone.localtime().strftime("%Y%m%d%H%M%S")
    password = generate_stk_password(timestamp)
    access_token = get_access_token()

    payload = {
        "BusinessShortCode": settings.MPESA_SHORTCODE,
        "Password": password,
        "Timestamp": timestamp,
        "CheckoutRequestID": str(checkout_request_id),
    }

    url = (
        f"{settings.MPESA_BASE_URL}"
        "/mpesa/stkpushquery/v1/query"
    )

    try:
        response = requests.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            timeout=settings.MPESA_REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

    except requests.RequestException as exc:
        logger.exception(
            "Daraja STK status query failed for %s.",
            checkout_request_id,
        )
        raise DarajaError(
            "Unable to verify the M-Pesa payment status."
        ) from exc

    except ValueError as exc:
        raise DarajaError(
            "M-Pesa returned an invalid status-query response."
        ) from exc

    return data
