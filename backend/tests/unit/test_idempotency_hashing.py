"""
Unit Tests for Canonical Idempotency Request Fingerprinting.
Adheres to IETF Idempotency-Key specification and RESERVA Milestone 4.
"""
import uuid
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import pytest

from app.schemas.booking import BookingCreateRequest
from app.services.booking_service import compute_canonical_request_hash


def test_deterministic_hash_same_inputs():
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    start = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    end = datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc)
    notes = "Court Booking"

    h1 = compute_canonical_request_hash(cid, rid, start, end, notes)
    h2 = compute_canonical_request_hash(cid, rid, start, end, notes)
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex string


def test_utc_normalization_yields_identical_hash():
    """Different timezone representations of the exact same physical instant produce identical hash."""
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    # 10:00 UTC
    start_utc = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    end_utc = datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc)

    # 15:30 IST is identical to 10:00 UTC
    ist = ZoneInfo("Asia/Kolkata")
    start_ist = datetime(2025, 6, 15, 15, 30, 0, tzinfo=ist)
    end_ist = datetime(2025, 6, 15, 16, 30, 0, tzinfo=ist)

    h_utc = compute_canonical_request_hash(cid, rid, start_utc, end_utc, "practice")
    h_ist = compute_canonical_request_hash(cid, rid, start_ist, end_ist, "practice")
    assert h_utc == h_ist


def test_notes_whitespace_and_none_sanitization():
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    start = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    end = datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc)

    h_none = compute_canonical_request_hash(cid, rid, start, end, None)
    h_empty = compute_canonical_request_hash(cid, rid, start, end, "")
    h_spaces = compute_canonical_request_hash(cid, rid, start, end, "   ")
    assert h_none == h_empty == h_spaces

    h_trimmed = compute_canonical_request_hash(cid, rid, start, end, "match")
    h_untrimmed = compute_canonical_request_hash(cid, rid, start, end, "  match \n")
    assert h_trimmed == h_untrimmed


def test_parameter_change_yields_different_hash():
    cid = uuid.uuid4()
    rid1 = uuid.uuid4()
    rid2 = uuid.uuid4()
    start1 = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    start2 = datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc)
    end = datetime(2025, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

    h_base = compute_canonical_request_hash(cid, rid1, start1, end, "a")
    h_diff_rid = compute_canonical_request_hash(cid, rid2, start1, end, "a")
    h_diff_start = compute_canonical_request_hash(cid, rid1, start2, end, "a")
    h_diff_notes = compute_canonical_request_hash(cid, rid1, start1, end, "b")

    assert h_base != h_diff_rid
    assert h_base != h_diff_start
    assert h_base != h_diff_notes


def test_naive_datetime_rejection():
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    naive_start = datetime(2025, 6, 15, 10, 0, 0)
    aware_end = datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="timezone-aware"):
        compute_canonical_request_hash(cid, rid, naive_start, aware_end, None)


def test_pydantic_schema_validation_and_normalization():
    rid = uuid.uuid4()
    # 1. Valid timezone-aware payload normalizes to UTC
    req = BookingCreateRequest(
        resource_id=rid,
        start_time=datetime(2025, 6, 15, 15, 30, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        end_time=datetime(2025, 6, 15, 16, 30, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        idempotency_key="test-key-1",
    )
    assert req.start_time.tzinfo == timezone.utc
    assert req.start_time.hour == 10
    assert req.start_time.minute == 0

    # 2. Naive datetime rejected
    with pytest.raises(ValueError):
        BookingCreateRequest(
            resource_id=rid,
            start_time=datetime(2025, 6, 15, 10, 0, 0),
            end_time=datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc),
            idempotency_key="test-key-2",
        )

    # 3. start_time >= end_time rejected
    with pytest.raises(ValueError):
        BookingCreateRequest(
            resource_id=rid,
            start_time=datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc),
            end_time=datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc),
            idempotency_key="test-key-3",
        )

