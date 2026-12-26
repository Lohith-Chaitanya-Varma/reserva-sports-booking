"""
Unit Tests for HMAC-SHA256 Signature Generation, Strict Header Parsing, and Verification.
Covers Scenarios 10 through 12 of Phase 2 Test Plan.
"""
import hashlib
import hmac
import json
import time
import pytest

from app.services.mock_gateway_service import (
    sign_webhook_payload,
    verify_webhook_signature,
)
from app.services.payment_exceptions import HMACSignatureVerificationError

TEST_SECRET = "test_webhook_secret_key_min_32_characters_123456"


class TestHMACSignature:
    """Verifies strict HMAC-SHA256 verification, syntax parsing, and raw byte preservation."""

    def test_scenario_10_valid_signature_succeeds(self):
        raw_body = b'{"event_id":"evt_1","data":{"status":"succeeded"}}'
        header_val, t, sig = sign_webhook_payload(raw_body, TEST_SECRET)
        assert verify_webhook_signature(raw_body, header_val, TEST_SECRET) is True

    @pytest.mark.parametrize("malformed_header", [
        "",                                         # Empty
        "v1=abc",                                   # Missing t
        "t=12345",                                  # Missing v1
        "t=123,v1=abc,extra=foo",                   # Extra element
        "t=123,t=456",                              # Duplicate t, missing v1
        "v1=abc,v1=def",                            # Duplicate v1, missing t
        "t=abc,v1=" + "a" * 64,                     # Non-numeric timestamp
        f"t={int(time.time())},v1=" + "g" * 64,     # Non-hex characters
        f"t={int(time.time())},v1=" + "a" * 63,     # Length != 64
        f"t={int(time.time())},v1=" + "a" * 65,     # Length != 64
        "malformed_no_equals_pair",                 # No key=val
    ])
    def test_scenario_10_malformed_header_rejections(self, malformed_header):
        raw_body = b'{"test":"data"}'
        with pytest.raises(HMACSignatureVerificationError):
            verify_webhook_signature(raw_body, malformed_header, TEST_SECRET)

    def test_scenario_10_duplicate_keys_rejected(self):
        t_now = int(time.time())
        hex_sig = "a" * 64
        dup_header = f"t={t_now},t={t_now},v1={hex_sig}"
        with pytest.raises(HMACSignatureVerificationError) as exc_info:
            verify_webhook_signature(b'{}', dup_header, TEST_SECRET)
        assert "Duplicate key" in str(exc_info.value) or "exactly two" in str(exc_info.value)

    def test_scenario_11_timestamp_skew_rejection(self):
        raw_body = b'{"event":"test"}'
        t_now = int(time.time())

        # Past skew > 300 seconds (e.g. 305s ago)
        header_past, _, _ = sign_webhook_payload(raw_body, TEST_SECRET, timestamp=t_now - 305)
        with pytest.raises(HMACSignatureVerificationError) as exc1:
            verify_webhook_signature(raw_body, header_past, TEST_SECRET)
        assert "Timestamp skew exceeds 300s" in str(exc1.value)

        # Future skew > 300 seconds (e.g. 305s ahead)
        header_future, _, _ = sign_webhook_payload(raw_body, TEST_SECRET, timestamp=t_now + 305)
        with pytest.raises(HMACSignatureVerificationError) as exc2:
            verify_webhook_signature(raw_body, header_future, TEST_SECRET)
        assert "Timestamp skew exceeds 300s" in str(exc2.value)

        # Acceptable skew (e.g. 150s ago)
        header_ok, _, _ = sign_webhook_payload(raw_body, TEST_SECRET, timestamp=t_now - 150)
        assert verify_webhook_signature(raw_body, header_ok, TEST_SECRET) is True

    def test_scenario_12_raw_byte_integrity_vs_json_reserialization(self):
        """
        Scenario 12: Preserves raw bytes.
        Verifies that re-serializing with altered whitespace fails signature verification.
        """
        # Raw body with non-standard spacing
        raw_body = b'{\n  "amount":  "125.50",\n  "currency":   "USD" \n}'
        header_val, _, _ = sign_webhook_payload(raw_body, TEST_SECRET)

        # Passing original raw body succeeds
        assert verify_webhook_signature(raw_body, header_val, TEST_SECRET) is True

        # Re-serializing through json dumps alters whitespace and byte sequence
        parsed = json.loads(raw_body)
        reserialized_bytes = json.dumps(parsed).encode("utf-8")

        # Must fail because cryptographic hash is calculated over raw network bytes
        with pytest.raises(HMACSignatureVerificationError) as exc_info:
            verify_webhook_signature(reserialized_bytes, header_val, TEST_SECRET)
        assert "HMAC signature mismatch" in str(exc_info.value)
