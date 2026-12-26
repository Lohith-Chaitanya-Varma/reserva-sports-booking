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


def test_seconds_precision_produces_distinct_hashes():
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    base_start = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
    base_end = datetime(2025, 6, 15, 11, 0, 0, tzinfo=timezone.utc)

    diff_start_sec = datetime(2025, 6, 15, 10, 0, 1, tzinfo=timezone.utc)
    diff_end_sec = datetime(2025, 6, 15, 11, 0, 1, tzinfo=timezone.utc)

    h_base = compute_canonical_request_hash(cid, rid, base_start, base_end, "sec")
    h_start_sec = compute_canonical_request_hash(cid, rid, diff_start_sec, base_end, "sec")
    h_end_sec = compute_canonical_request_hash(cid, rid, base_start, diff_end_sec, "sec")
    h_both_sec = compute_canonical_request_hash(cid, rid, diff_start_sec, diff_end_sec, "sec")

    assert len({h_base, h_start_sec, h_end_sec, h_both_sec}) == 4


def test_microseconds_precision_produces_distinct_hashes():
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    base_start = datetime(2025, 6, 15, 10, 0, 0, 0, tzinfo=timezone.utc)
    base_end = datetime(2025, 6, 15, 11, 0, 0, 0, tzinfo=timezone.utc)

    diff_start_us = datetime(2025, 6, 15, 10, 0, 0, 1, tzinfo=timezone.utc)
    diff_end_us = datetime(2025, 6, 15, 11, 0, 0, 1, tzinfo=timezone.utc)
    diff_start_frac = datetime(2025, 6, 15, 10, 0, 0, 123456, tzinfo=timezone.utc)

    h_base = compute_canonical_request_hash(cid, rid, base_start, base_end, "us")
    h_start_1us = compute_canonical_request_hash(cid, rid, diff_start_us, base_end, "us")
    h_end_1us = compute_canonical_request_hash(cid, rid, base_start, diff_end_us, "us")
    h_frac_us = compute_canonical_request_hash(cid, rid, diff_start_frac, base_end, "us")

    assert len({h_base, h_start_1us, h_end_1us, h_frac_us}) == 4
    # Identical sub-second inputs remain deterministic
    assert h_frac_us == compute_canonical_request_hash(cid, rid, diff_start_frac, base_end, "us")


def test_equivalent_instants_with_microseconds_across_offsets_match():
    cid = uuid.uuid4()
    rid = uuid.uuid4()
    start_utc = datetime(2025, 6, 15, 10, 15, 25, 123456, tzinfo=timezone.utc)
    end_utc = datetime(2025, 6, 15, 11, 15, 25, 654321, tzinfo=timezone.utc)

    ist = ZoneInfo("Asia/Kolkata")  # +05:30
    ny = ZoneInfo("America/New_York")  # -04:00 in June (EDT)
    fixed_plus_2 = timezone(timedelta(hours=2))

    h_utc = compute_canonical_request_hash(cid, rid, start_utc, end_utc, "tz-test")
    h_ist = compute_canonical_request_hash(
        cid, rid, start_utc.astimezone(ist), end_utc.astimezone(ist), "tz-test"
    )
    h_ny = compute_canonical_request_hash(
        cid, rid, start_utc.astimezone(ny), end_utc.astimezone(ny), "tz-test"
    )
    h_fixed = compute_canonical_request_hash(
        cid, rid, start_utc.astimezone(fixed_plus_2), end_utc.astimezone(fixed_plus_2), "tz-test"
    )
    assert h_utc == h_ist == h_ny == h_fixed

    # Verify BookingCreateRequest preserves seconds and microseconds through UTC normalization
    req_ny = BookingCreateRequest(
        resource_id=rid,
        start_time=start_utc.astimezone(ny),
        end_time=end_utc.astimezone(ny),
        idempotency_key="key-subsec-tz",
        notes="tz-test",
    )
    assert req_ny.start_time.second == 25
    assert req_ny.start_time.microsecond == 123456
    assert req_ny.end_time.second == 25
    assert req_ny.end_time.microsecond == 654321
    assert compute_canonical_request_hash(cid, req_ny.resource_id, req_ny.start_time, req_ny.end_time, req_ny.notes) == h_utc

