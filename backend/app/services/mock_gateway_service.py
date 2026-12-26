"""
Mock Payment Gateway Service adhering to RESERVA Milestone 5 Blueprint.
Provides cryptographic signing, strict header verification on raw bytes,
and standardized mock webhook payload construction.
"""
import hashlib
import hmac
import json
import re
import time
from typing import Optional
import uuid

from app.models.booking import Booking
from app.models.payment import Payment
from app.services.payment_exceptions import HMACSignatureVerificationError


def sign_webhook_payload(
    raw_body: bytes,
    secret: str,
    timestamp: Optional[int] = None,
) -> tuple[str, int, str]:
    """
    Computes HMAC-SHA256 signature for raw_body bytes.
    Returns (header_value, timestamp, hex_signature).
    Header format: 't=<timestamp>,v1=<hex_signature>'.
    """
    t = timestamp if timestamp is not None else int(time.time())
    signed_payload = f"{t}.".encode("utf-8") + raw_body
    sig = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    header_val = f"t={t},v1={sig}"
    return header_val, t, sig


def verify_webhook_signature(
    raw_body: bytes,
    header_val: str,
    secret: str,
    tolerance_seconds: int = 300,
) -> bool:
    """
    Strictly parses 't=<timestamp>,v1=<hex>' header and validates HMAC-SHA256 signature.
    Enforces:
    1. Exactly one 't' and one 'v1' key (no extra or duplicate keys).
    2. 't' is integer.
    3. 'v1' is 64 hex characters.
    4. |current_time - t| <= tolerance_seconds.
    5. hmac.compare_digest(expected, v1).
    Raises HMACSignatureVerificationError on failure.
    """
    if not header_val or not isinstance(header_val, str):
        raise HMACSignatureVerificationError("Missing or empty signature header.")

    parts = [p.strip() for p in header_val.split(",") if p.strip()]
    if len(parts) != 2:
        raise HMACSignatureVerificationError("Signature header must contain exactly two comma-separated key-value elements.")

    parsed: dict[str, str] = {}
    for part in parts:
        kv = part.split("=", 1)
        if len(kv) != 2:
            raise HMACSignatureVerificationError(f"Malformed key-value element: {part}")
        k, v = kv[0].strip(), kv[1].strip()
        if k in parsed:
            raise HMACSignatureVerificationError(f"Duplicate key '{k}' in signature header.")
        parsed[k] = v

    if set(parsed.keys()) != {"t", "v1"}:
        raise HMACSignatureVerificationError("Signature header must contain exactly 't' and 'v1' keys.")

    t_str = parsed["t"]
    if not t_str.isdigit():
        raise HMACSignatureVerificationError("Timestamp 't' must be an integer.")
    t = int(t_str)

    v1 = parsed["v1"]
    if len(v1) != 64 or not re.fullmatch(r"^[0-9a-fA-F]{64}$", v1):
        raise HMACSignatureVerificationError("Signature 'v1' must be a 64-character hexadecimal string.")

    current_time = int(time.time())
    if abs(current_time - t) > tolerance_seconds:
        raise HMACSignatureVerificationError(f"Timestamp skew exceeds {tolerance_seconds}s tolerance.")

    signed_payload = f"{t}.".encode("utf-8") + raw_body
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected, v1):
        raise HMACSignatureVerificationError("HMAC signature mismatch.")

    return True


def generate_mock_webhook_payload(
    event_type: str,
    payment: Payment,
    booking: Booking,
    failure_reason: Optional[str] = None,
) -> tuple[dict, bytes]:
    """
    Builds standardized webhook event dictionary and utf-8 encoded raw JSON bytes.
    Matches schema:
    {
      "event_id": "evt_...",
      "type": event_type,
      "created": <unix_ts>,
      "data": {
        "payment_id": str(payment.id),
        "booking_id": str(booking.id),
        "amount": "125.50",
        "currency": "USD",
        "status": "succeeded" | "failed",
        "mock_provider_ref": "ch_mock_...",
        "failure_reason": failure_reason
      }
    }
    """
    payload_dict = {
        "event_id": f"evt_{uuid.uuid4().hex[:16]}",
        "type": event_type,
        "created": int(time.time()),
        "data": {
            "payment_id": str(payment.id),
            "booking_id": str(booking.id),
            "amount": f"{payment.amount:.2f}",
            "currency": payment.currency,
            "status": "succeeded" if event_type == "payment.succeeded" else "failed",
            "mock_provider_ref": f"ch_mock_{uuid.uuid4().hex[:16]}",
            "failure_reason": failure_reason,
        },
    }
    raw_bytes = json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
    return payload_dict, raw_bytes
