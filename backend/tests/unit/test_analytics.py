"""
Unit Tests for M5 Phase 4 Analytics Service & Schemas (Plan v2.3).
Pure domain math, DST timezone windows, strict Payment.processed_at revenue attribution,
anomaly diagnostics, zero-filled trend construction, and schema validation invariants.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import logging
from typing import Optional
import uuid
from zoneinfo import ZoneInfoNotFoundError

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest
from pydantic import ValidationError

from app.api.deps import get_current_user, get_db
from app.api.v1.analytics import router as analytics_router
from app.core.exceptions import ReservaException, ValidationException, reserva_exception_handler
from app.models.enums import BookingStatus, PaymentStatus, UserRole
from app.models.facility import Facility
from app.models.operating_hours import OperatingHours
from app.models.user import User
from app.schemas.admin import AdminUserFilterParams, AdminUserStatusUpdateRequest
from app.schemas.analytics import (
    DailyTrendPoint,
    FacilityOverviewResponse,
    FacilityPeakHoursQuery,
    FacilityPeakHoursResponse,
    FacilityTrendsQuery,
    FacilityTrendsResponse,
    PeakHourBucket,
    PlatformOverviewResponse,
)
from app.services import analytics_service


@dataclass
class _BookingStub:
    id: uuid.UUID
    status: BookingStatus
    start_time: Optional[datetime] = None
    time_range: Optional[object] = None


@dataclass
class _RangeStub:
    lower: datetime
    upper: Optional[datetime] = None


@dataclass
class _PaymentStub:
    id: uuid.UUID
    status: PaymentStatus
    amount: Decimal
    processed_at: Optional[datetime]
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


def _make_hours(
    day_of_week: int,
    open_t: Optional[time],
    close_t: Optional[time],
    *,
    is_closed: bool = False,
    is_24_hours: bool = False,
) -> OperatingHours:
    return OperatingHours(
        facility_id=uuid.uuid4(),
        day_of_week=day_of_week,
        is_closed=is_closed,
        is_24_hours=is_24_hours,
        open_time=open_t,
        close_time=close_t,
    )


class TestDateWindowAndTimezoneBoundaries:
    """Tests facility-local date window math and UTC/DST conversions."""

    def test_positive_offset_timezone_rollover_asia_kolkata(self):
        # 2026-11-27T20:00:00Z == 2026-11-28T01:30:00+05:30 (IST)
        ref_utc = datetime(2026, 11, 27, 20, 0, 0, tzinfo=timezone.utc)
        start_d, end_d, win_start, win_end = analytics_service.resolve_local_date_window_utc(
            "Asia/Kolkata", period_days=7, reference_utc=ref_utc
        )

        assert end_d == date(2026, 11, 28)
        assert start_d == date(2026, 11, 22)
        assert win_start == datetime(2026, 11, 21, 18, 30, 0, tzinfo=timezone.utc)
        assert win_end == datetime(2026, 11, 28, 18, 30, 0, tzinfo=timezone.utc)
        assert (end_d - start_d).days + 1 == 7

    def test_negative_offset_timezone_rollover_america_new_york(self):
        # 2026-11-27T03:00:00Z == 2026-11-26T22:00:00-05:00 (EST)
        ref_utc = datetime(2026, 11, 27, 3, 0, 0, tzinfo=timezone.utc)
        start_d, end_d, win_start, win_end = analytics_service.resolve_local_date_window_utc(
            "America/New_York", period_days=1, reference_utc=ref_utc
        )

        assert start_d == date(2026, 11, 26)
        assert end_d == date(2026, 11, 26)
        assert win_start == datetime(2026, 11, 26, 5, 0, 0, tzinfo=timezone.utc)
        assert win_end == datetime(2026, 11, 27, 5, 0, 0, tzinfo=timezone.utc)

    def test_dst_spring_forward_23_hour_window_america_new_york(self):
        # 2025-03-09 in America/New_York loses 02:00-03:00 -> physical day is 23 hours
        ref_utc = datetime(2025, 3, 9, 15, 0, 0, tzinfo=timezone.utc)
        start_d, end_d, win_start, win_end = analytics_service.resolve_local_date_window_utc(
            "America/New_York", period_days=1, reference_utc=ref_utc
        )

        assert start_d == date(2025, 3, 9)
        assert end_d == date(2025, 3, 9)
        assert win_start == datetime(2025, 3, 9, 5, 0, 0, tzinfo=timezone.utc)
        assert win_end == datetime(2025, 3, 10, 4, 0, 0, tzinfo=timezone.utc)
        assert (win_end - win_start) == timedelta(hours=23)

    def test_dst_fall_back_25_hour_window_america_new_york(self):
        # 2025-11-02 in America/New_York repeats 01:00-02:00 -> physical day is 25 hours
        ref_utc = datetime(2025, 11, 2, 15, 0, 0, tzinfo=timezone.utc)
        start_d, end_d, win_start, win_end = analytics_service.resolve_local_date_window_utc(
            "America/New_York", period_days=1, reference_utc=ref_utc
        )

        assert start_d == date(2025, 11, 2)
        assert end_d == date(2025, 11, 2)
        assert win_start == datetime(2025, 11, 2, 4, 0, 0, tzinfo=timezone.utc)
        assert win_end == datetime(2025, 11, 3, 5, 0, 0, tzinfo=timezone.utc)
        assert (win_end - win_start) == timedelta(hours=25)

    def test_max_period_365_days_and_invalid_period_rejection(self):
        ref_utc = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
        start_d, end_d, _, _ = analytics_service.resolve_local_date_window_utc(
            "UTC", period_days=365, reference_utc=ref_utc
        )
        assert (end_d - start_d).days + 1 == 365

        for invalid_days in (0, -1, 366):
            with pytest.raises(ValidationException):
                analytics_service.resolve_local_date_window_utc(
                    "UTC", period_days=invalid_days, reference_utc=ref_utc
                )

        with pytest.raises(ZoneInfoNotFoundError):
            analytics_service.resolve_local_date_window_utc(
                "Invalid/Zone", period_days=30, reference_utc=ref_utc
            )


class TestUtilisationCalculations:
    """Tests slot utilisation math, zero-capacity guards, clamping, and DST/blackout/overnight cases."""

    def test_zero_capacity_guards_return_zero(self):
        start_d = date(2026, 11, 20)
        end_d = date(2026, 11, 26)
        win_start = datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc)
        win_end = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
        hours = {d: _make_hours(d, time(8, 0), time(20, 0)) for d in range(7)}

        # 1. Zero active resources
        assert (
            analytics_service.compute_window_utilisation_rate(
                [(win_start, win_start + timedelta(hours=2))],
                win_start,
                win_end,
                start_d,
                end_d,
                "UTC",
                hours,
                set(),
                active_resource_count=0,
            )
            == Decimal("0.0000")
        )

        # 2. All days closed or unconfigured
        closed_hours = {d: _make_hours(d, None, None, is_closed=True) for d in range(7)}
        assert (
            analytics_service.compute_window_utilisation_rate(
                [], win_start, win_end, start_d, end_d, "UTC", closed_hours, set(), 2
            )
            == Decimal("0.0000")
        )
        assert (
            analytics_service.compute_window_utilisation_rate(
                [], win_start, win_end, start_d, end_d, "UTC", {}, set(), 2
            )
            == Decimal("0.0000")
        )

        # 3. All dates suppressed by blackouts
        all_blackouts = {start_d + timedelta(days=i) for i in range(7)}
        assert (
            analytics_service.compute_window_utilisation_rate(
                [], win_start, win_end, start_d, end_d, "UTC", hours, all_blackouts, 2
            )
            == Decimal("0.0000")
        )

    def test_partial_and_full_utilisation_with_blackout_and_overnight(self):
        # 2 days: 2026-11-26 (open 20:00 -> 02:00 overnight = 6h) & 2026-11-27 (blackout = 0h)
        start_d = date(2026, 11, 26)
        end_d = date(2026, 11, 27)
        win_start = datetime(2026, 11, 26, 0, 0, tzinfo=timezone.utc)
        win_end = datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc)
        hours = {d: _make_hours(d, time(20, 0), time(2, 0)) for d in range(7)}
        blackouts = {date(2026, 11, 27)}

        # 2 active resources * 6 open hours = 12 capacity hours; 3 confirmed hours -> 0.2500
        bookings = [
            (
                datetime(2026, 11, 26, 20, 0, tzinfo=timezone.utc),
                datetime(2026, 11, 26, 23, 0, tzinfo=timezone.utc),
            )
        ]
        rate = analytics_service.compute_window_utilisation_rate(
            bookings, win_start, win_end, start_d, end_d, "UTC", hours, blackouts, 2
        )
        assert rate == Decimal("0.2500")

        # Full capacity (12h / 12h -> 1.0000)
        full_bookings = [
            (
                datetime(2026, 11, 26, 20, 0, tzinfo=timezone.utc),
                datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
            ),
            (
                datetime(2026, 11, 26, 20, 0, tzinfo=timezone.utc),
                datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
            ),
        ]
        assert (
            analytics_service.compute_window_utilisation_rate(
                full_bookings, win_start, win_end, start_d, end_d, "UTC", hours, blackouts, 2
            )
            == Decimal("1.0000")
        )

    def test_boundary_clamping_and_overcapacity_clamp(self):
        # Single 10h UTC day, 1 active resource => 10h total capacity
        d = date(2026, 11, 27)
        win_start = datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
        win_end = datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc)
        hours = {i: _make_hours(i, time(8, 0), time(18, 0)) for i in range(7)}

        # Booking spans 22:00 prev day to 02:00 current day (4h total, only 2h inside window)
        straddling = [
            (
                datetime(2026, 11, 26, 22, 0, tzinfo=timezone.utc),
                datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
            )
        ]
        assert (
            analytics_service.compute_window_utilisation_rate(
                straddling, win_start, win_end, d, d, "UTC", hours, set(), 1
            )
            == Decimal("0.2000")
        )

        # Overcapacity (e.g. historical bookings on now-deactivated resources) clamps at 1.0000
        over = [
            (win_start, win_start + timedelta(hours=10)),
            (win_start, win_start + timedelta(hours=5)),
        ]
        assert (
            analytics_service.compute_window_utilisation_rate(
                over, win_start, win_end, d, d, "UTC", hours, set(), 1
            )
            == Decimal("1.0000")
        )

    def test_dst_24h_utilisation_respects_23h_and_25h_days(self):
        # Spring forward 23h continuous day on 2025-03-09 -> 23h confirmed = 1.0000
        _, _, ws_23, we_23 = analytics_service.resolve_local_date_window_utc(
            "America/New_York", 1, datetime(2025, 3, 9, 12, 0, tzinfo=timezone.utc)
        )
        hours_24 = {i: _make_hours(i, None, None, is_24_hours=True) for i in range(7)}
        assert (
            analytics_service.compute_window_utilisation_rate(
                [(ws_23, we_23)],
                ws_23,
                we_23,
                date(2025, 3, 9),
                date(2025, 3, 9),
                "America/New_York",
                hours_24,
                set(),
                1,
            )
            == Decimal("1.0000")
        )

        # Fall back 25h continuous day on 2025-11-02 -> 12.5h confirmed = 0.5000
        _, _, ws_25, we_25 = analytics_service.resolve_local_date_window_utc(
            "America/New_York", 1, datetime(2025, 11, 2, 12, 0, tzinfo=timezone.utc)
        )
        assert (
            analytics_service.compute_window_utilisation_rate(
                [(ws_25, ws_25 + timedelta(hours=12, minutes=30))],
                ws_25,
                we_25,
                date(2025, 11, 2),
                date(2025, 11, 2),
                "America/New_York",
                hours_24,
                set(),
                1,
            )
            == Decimal("0.5000")
        )


class TestStrictRevenueAttributionAndDiagnostics:
    """Tests Payment.processed_at revenue attribution, status filtering, and NULL anomaly diagnostics."""

    def test_revenue_grouped_strictly_by_processed_at_ignoring_created_and_updated_at(self, caplog):
        # processed_at is 2026-11-27T19:00:00Z -> 2026-11-28 00:30 IST
        # created_at & updated_at sit on entirely different dates and must be ignored.
        p = _PaymentStub(
            id=uuid.uuid4(),
            status=PaymentStatus.SUCCEEDED,
            amount=Decimal("125.50"),
            processed_at=datetime(2026, 11, 27, 19, 0, 0, tzinfo=timezone.utc),
            created_at=datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2026, 11, 29, 10, 0, 0, tzinfo=timezone.utc),
        )
        with caplog.at_level(logging.ERROR, logger=analytics_service.logger.name):
            result = analytics_service.aggregate_daily_revenue_strict([p], "Asia/Kolkata")

        assert result == {date(2026, 11, 28): Decimal("125.50")}
        assert len(caplog.records) == 0

    def test_excludes_pending_failed_disputed_refund_required_and_refunded_payments(self, caplog):
        ts = datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)
        payments = [
            _PaymentStub(uuid.uuid4(), PaymentStatus.SUCCEEDED, Decimal("80.00"), ts),
            _PaymentStub(uuid.uuid4(), PaymentStatus.PENDING, Decimal("40.00"), ts),
            _PaymentStub(uuid.uuid4(), PaymentStatus.FAILED, Decimal("50.00"), ts),
            _PaymentStub(uuid.uuid4(), PaymentStatus.DISPUTED, Decimal("60.00"), ts),
            _PaymentStub(uuid.uuid4(), PaymentStatus.REFUND_REQUIRED, Decimal("70.00"), ts),
            _PaymentStub(uuid.uuid4(), PaymentStatus.REFUNDED, Decimal("90.00"), ts),
        ]

        with caplog.at_level(logging.ERROR, logger=analytics_service.logger.name):
            result = analytics_service.aggregate_daily_revenue_strict(payments, "UTC")

        assert result == {date(2026, 11, 27): Decimal("80.00")}
        # Non-succeeded statuses with or without processed_at must NOT trigger NULL anomaly error
        assert len(caplog.records) == 0

    def test_excludes_succeeded_payment_with_null_processed_at_and_logs_error(self, caplog):
        fac_id = uuid.uuid4()
        bad_id = uuid.uuid4()
        good_ts = datetime(2026, 11, 27, 10, 0, 0, tzinfo=timezone.utc)

        payments = [
            _PaymentStub(
                id=uuid.uuid4(),
                status=PaymentStatus.SUCCEEDED,
                amount=Decimal("100.00"),
                processed_at=good_ts,
            ),
            _PaymentStub(
                id=bad_id,
                status=PaymentStatus.SUCCEEDED,
                amount=Decimal("500.00"),
                processed_at=None,
                created_at=good_ts,
                updated_at=good_ts,
            ),
            # Pending payment with None processed_at is normal and must NOT be flagged
            _PaymentStub(
                id=uuid.uuid4(),
                status=PaymentStatus.PENDING,
                amount=Decimal("25.00"),
                processed_at=None,
            ),
        ]

        with caplog.at_level(logging.ERROR, logger=analytics_service.logger.name):
            result = analytics_service.aggregate_daily_revenue_strict(
                payments, "UTC", facility_id=fac_id
            )

        assert result == {date(2026, 11, 27): Decimal("100.00")}
        assert len(caplog.records) == 1
        rec = caplog.records[0]
        assert rec.levelno == logging.ERROR
        assert rec.event == "succeeded_payment_missing_processed_at"
        assert rec.scope == str(fac_id)
        assert rec.anomalous_count == 1
        assert str(bad_id) in rec.anomalous_payment_ids

    def test_half_open_window_boundary_filtering_and_dst_conversion(self):
        # Window covers 2025-03-09 in America/New_York: [05:00Z, 2025-03-10T04:00Z)
        _, _, ws, we = analytics_service.resolve_local_date_window_utc(
            "America/New_York", 1, datetime(2025, 3, 9, 12, 0, tzinfo=timezone.utc)
        )
        before = _PaymentStub(
            uuid.uuid4(), PaymentStatus.SUCCEEDED, Decimal("10.00"), ws - timedelta(seconds=1)
        )
        at_start = _PaymentStub(
            uuid.uuid4(), PaymentStatus.SUCCEEDED, Decimal("25.00"), ws
        )
        just_before_end = _PaymentStub(
            uuid.uuid4(), PaymentStatus.SUCCEEDED, Decimal("35.00"), we - timedelta(seconds=1)
        )
        at_end = _PaymentStub(
            uuid.uuid4(), PaymentStatus.SUCCEEDED, Decimal("99.00"), we
        )

        result = analytics_service.aggregate_daily_revenue_strict(
            [before, at_start, just_before_end, at_end],
            "America/New_York",
            window_start_utc=ws,
            window_end_utc=we,
        )
        assert result == {date(2025, 3, 9): Decimal("60.00")}


class TestZeroFilledDailyTrendsAndSchemas:
    """Tests continuous zero-filled daily trends and analytics/admin schema validation."""

    def test_zero_filled_trends_exact_length_and_ascending_dates(self):
        start_d = date(2026, 11, 1)
        end_d = date(2026, 11, 30)  # 30 days
        counts = {
            date(2026, 11, 3): (4, 3),
            date(2026, 11, 20): (2, 1),
        }
        revs = {
            date(2026, 11, 3): Decimal("150.00"),
            date(2026, 11, 25): Decimal("75.5"),
        }

        points = analytics_service.build_zero_filled_trends(start_d, end_d, counts, revs)

        assert len(points) == 30
        assert [p.date for p in points] == [start_d + timedelta(days=i) for i in range(30)]
        # Nov 1 (quiet day)
        assert points[0].booking_count == 0
        assert points[0].confirmed_bookings == 0
        assert points[0].daily_revenue == Decimal("0.00")
        # Nov 3 (active booking + revenue)
        assert points[2].booking_count == 4
        assert points[2].confirmed_bookings == 3
        assert points[2].daily_revenue == Decimal("150.00")
        # Nov 25 (revenue-only day from prior booking settled today)
        assert points[24].booking_count == 0
        assert points[24].confirmed_bookings == 0
        assert points[24].daily_revenue == Decimal("75.50")

    def test_schema_validation_boundaries_and_invariants(self):
        assert FacilityTrendsQuery().period_days == 30
        with pytest.raises(ValidationError):
            FacilityTrendsQuery(period_days=0)
        with pytest.raises(ValidationError):
            FacilityTrendsQuery(period_days=366)
        with pytest.raises(ValidationError):
            FacilityTrendsQuery(period_days=30, unexpected="x")

        with pytest.raises(ValidationError):
            DailyTrendPoint(
                date=date(2026, 11, 27),
                booking_count=2,
                confirmed_bookings=3,
                daily_revenue=Decimal("10.00"),
            )

        with pytest.raises(ValidationError):
            FacilityOverviewResponse(
                facility_id=uuid.uuid4(),
                facility_name="Club",
                facility_timezone="UTC",
                total_bookings=3,
                confirmed_bookings=2,
                cancelled_bookings=2,
                total_revenue=Decimal("0.00"),
                total_booking_hours=Decimal("0.00"),
                utilisation_rate=Decimal("0.0000"),
            )

        with pytest.raises(ValidationError):
            PlatformOverviewResponse(
                total_users=2,
                active_users=3,
                total_customers=1,
                total_owners=1,
                total_facilities=0,
                active_facilities=0,
                total_bookings=0,
                confirmed_bookings=0,
                platform_gmv=Decimal("0.00"),
            )

        with pytest.raises(ValidationError):
            AdminUserStatusUpdateRequest(is_active=False, request_erasure=True)

        assert AdminUserFilterParams(search="   ").search is None
        ftr = FacilityTrendsResponse(
            facility_id=uuid.uuid4(),
            facility_timezone="UTC",
            period_days=1,
            trends=[],
        )
        assert ftr.period_days == 1

        # Overview period consistency defaults & span validation
        ov_default = FacilityOverviewResponse(
            facility_id=uuid.uuid4(),
            facility_name="Club",
            facility_timezone="UTC",
            total_bookings=5,
            confirmed_bookings=3,
            cancelled_bookings=1,
            total_revenue=Decimal("100.00"),
            total_booking_hours=Decimal("3.00"),
            utilisation_rate=Decimal("0.1000"),
        )
        assert ov_default.totals_scope == "all_time"
        assert ov_default.utilisation_scope == "trailing_period_days"
        assert ov_default.utilisation_window_start_date is None
        assert ov_default.utilisation_window_end_date is None

        with pytest.raises(ValidationError):
            FacilityOverviewResponse(
                facility_id=uuid.uuid4(),
                facility_name="Club",
                facility_timezone="UTC",
                total_bookings=1,
                confirmed_bookings=1,
                cancelled_bookings=0,
                total_revenue=Decimal("10.00"),
                total_booking_hours=Decimal("1.00"),
                utilisation_rate=Decimal("0.1000"),
                period_days=7,
                utilisation_window_start_date=date(2026, 11, 1),
                utilisation_window_end_date=None,
            )

        with pytest.raises(ValidationError):
            FacilityOverviewResponse(
                facility_id=uuid.uuid4(),
                facility_name="Club",
                facility_timezone="UTC",
                total_bookings=1,
                confirmed_bookings=1,
                cancelled_bookings=0,
                total_revenue=Decimal("10.00"),
                total_booking_hours=Decimal("1.00"),
                utilisation_rate=Decimal("0.1000"),
                period_days=7,
                utilisation_window_start_date=date(2026, 11, 1),
                utilisation_window_end_date=date(2026, 11, 10),
            )


class TestPeakHoursDistributionAndAuthGuards:
    """Unit tests for 24-hour distribution, zero-fill, TZ/DST boundaries, status filtering, and RBAC."""

    def test_zero_filled_24_buckets_ties_and_empty_peaks(self):
        empty_dist, empty_total, empty_peaks = analytics_service.build_zero_filled_peak_hours({})
        assert len(empty_dist) == 24
        assert [b.hour for b in empty_dist] == list(range(24))
        assert all(b.confirmed_bookings == 0 for b in empty_dist)
        assert empty_total == 0
        assert empty_peaks == []

        tied_dist, tied_total, tied_peaks = analytics_service.build_zero_filled_peak_hours(
            {9: 4, 18: 4, 21: 2, 0: 1}
        )
        assert len(tied_dist) == 24
        assert [b.hour for b in tied_dist] == list(range(24))
        assert tied_total == 11
        assert tied_peaks == [9, 18]
        assert tied_dist[0].confirmed_bookings == 1
        assert tied_dist[9].confirmed_bookings == 4
        assert tied_dist[18].confirmed_bookings == 4
        assert tied_dist[21].confirmed_bookings == 2
        assert tied_dist[23].confirmed_bookings == 0

        resp = FacilityPeakHoursResponse(
            facility_id=uuid.uuid4(),
            facility_timezone="UTC",
            period_days=7,
            period_start_date=date(2026, 11, 20),
            period_end_date=date(2026, 11, 26),
            total_confirmed_bookings=tied_total,
            peak_hours=tied_peaks,
            hourly_distribution=tied_dist,
        )
        assert resp.counted_status == "confirmed"
        assert len(resp.hourly_distribution) == 24

    def test_peak_hour_schema_validation_rejects_invalid_buckets_or_bounds(self):
        assert FacilityPeakHoursQuery().period_days == 30
        with pytest.raises(ValidationError):
            FacilityPeakHoursQuery(period_days=0)
        with pytest.raises(ValidationError):
            FacilityPeakHoursQuery(period_days=366)

        with pytest.raises(ValidationError):
            PeakHourBucket(hour=24, confirmed_bookings=0)

        # Fewer than 24 buckets rejected
        with pytest.raises(ValidationError):
            FacilityPeakHoursResponse(
                facility_id=uuid.uuid4(),
                facility_timezone="UTC",
                period_days=1,
                period_start_date=date(2026, 11, 26),
                period_end_date=date(2026, 11, 26),
                total_confirmed_bookings=0,
                peak_hours=[],
                hourly_distribution=[PeakHourBucket(hour=h, confirmed_bookings=0) for h in range(23)],
            )

        # Non-empty peak_hours when total is 0 rejected
        zeros = [PeakHourBucket(hour=h, confirmed_bookings=0) for h in range(24)]
        with pytest.raises(ValidationError):
            FacilityPeakHoursResponse(
                facility_id=uuid.uuid4(),
                facility_timezone="UTC",
                period_days=1,
                period_start_date=date(2026, 11, 26),
                period_end_date=date(2026, 11, 26),
                total_confirmed_bookings=0,
                peak_hours=[0],
                hourly_distribution=zeros,
            )

    def test_booking_status_inclusion_and_exclusion(self):
        ts = datetime(2026, 11, 27, 14, 0, 0, tzinfo=timezone.utc)
        records = [
            _BookingStub(uuid.uuid4(), BookingStatus.CONFIRMED, time_range=_RangeStub(ts)),
            _BookingStub(uuid.uuid4(), BookingStatus.CONFIRMED, start_time=ts + timedelta(hours=1)),
            _BookingStub(uuid.uuid4(), BookingStatus.PENDING_HOLD, start_time=ts),
            _BookingStub(uuid.uuid4(), BookingStatus.PENDING_PAYMENT, start_time=ts),
            _BookingStub(uuid.uuid4(), BookingStatus.CANCELLED, start_time=ts),
            _BookingStub(uuid.uuid4(), BookingStatus.EXPIRED, start_time=ts),
            _BookingStub(uuid.uuid4(), BookingStatus.PAYMENT_FAILED, start_time=ts),
        ]

        counts = analytics_service.aggregate_confirmed_peak_hours(records, "UTC")
        assert counts == {14: 1, 15: 1}
        dist, total, peaks = analytics_service.build_zero_filled_peak_hours(counts)
        assert total == 2
        assert peaks == [14, 15]
        assert dist[14].confirmed_bookings == 1
        assert dist[15].confirmed_bookings == 1

    def test_facility_local_tz_conversion_and_utc_date_boundaries(self):
        # Reference instant: 2026-11-27T20:00:00Z == 2026-11-28 01:30:00+05:30 (IST)
        # Period 1 day in Asia/Kolkata spans [2026-11-27T18:30:00Z, 2026-11-28T18:30:00Z)
        ref_utc = datetime(2026, 11, 27, 20, 0, 0, tzinfo=timezone.utc)
        _, _, ws, we = analytics_service.resolve_local_date_window_utc(
            "Asia/Kolkata", period_days=1, reference_utc=ref_utc
        )

        # Excluded: 18:29:59Z (23:59:59 IST on previous local day)
        before_ist_midnight = _BookingStub(
            uuid.uuid4(),
            BookingStatus.CONFIRMED,
            start_time=datetime(2026, 11, 27, 18, 29, 59, tzinfo=timezone.utc),
        )
        # Included: 18:30:00Z -> 00:00 IST (hour 0)
        at_ist_midnight = _BookingStub(
            uuid.uuid4(),
            BookingStatus.CONFIRMED,
            start_time=datetime(2026, 11, 27, 18, 30, 0, tzinfo=timezone.utc),
        )
        # Included: 2026-11-28T18:15:00Z -> 23:45 IST (hour 23)
        late_ist = _BookingStub(
            uuid.uuid4(),
            BookingStatus.CONFIRMED,
            start_time=datetime(2026, 11, 28, 18, 15, 0, tzinfo=timezone.utc),
        )
        # Excluded: 2026-11-28T18:30:00Z -> next local day 00:00 IST
        next_ist_midnight = _BookingStub(
            uuid.uuid4(),
            BookingStatus.CONFIRMED,
            start_time=datetime(2026, 11, 28, 18, 30, 0, tzinfo=timezone.utc),
        )

        counts = analytics_service.aggregate_confirmed_peak_hours(
            [before_ist_midnight, at_ist_midnight, late_ist, next_ist_midnight],
            "Asia/Kolkata",
            window_start_utc=ws,
            window_end_utc=we,
        )
        assert counts == {0: 1, 23: 1}

        # Fractional 45m offset: Pacific/Chatham (+13:45 in standard/DST Nov)
        # 2026-11-27T10:30:00Z == 2026-11-28 00:15:00+13:45 -> hour 0
        chatham_booking = _BookingStub(
            uuid.uuid4(),
            BookingStatus.CONFIRMED,
            start_time=datetime(2026, 11, 27, 10, 30, 0, tzinfo=timezone.utc),
        )
        assert analytics_service.aggregate_confirmed_peak_hours(
            [chatham_booking], "Pacific/Chatham"
        ) == {0: 1}

    def test_dst_spring_forward_and_fall_back_hourly_bucketing(self):
        # 1. Spring forward 2025-03-09 in America/New_York (02:00 -> 03:00 skipped)
        _, _, ws_sf, we_sf = analytics_service.resolve_local_date_window_utc(
            "America/New_York", 1, datetime(2025, 3, 9, 15, 0, 0, tzinfo=timezone.utc)
        )
        sf_bookings = [
            # 06:30Z = 01:30 EST (hour 1)
            _BookingStub(
                uuid.uuid4(),
                BookingStatus.CONFIRMED,
                start_time=datetime(2025, 3, 9, 6, 30, 0, tzinfo=timezone.utc),
            ),
            # 07:00Z = 03:00 EDT (hour 3, hour 2 never exists)
            _BookingStub(
                uuid.uuid4(),
                BookingStatus.CONFIRMED,
                start_time=datetime(2025, 3, 9, 7, 0, 0, tzinfo=timezone.utc),
            ),
        ]
        sf_counts = analytics_service.aggregate_confirmed_peak_hours(
            sf_bookings, "America/New_York", window_start_utc=ws_sf, window_end_utc=we_sf
        )
        assert sf_counts == {1: 1, 3: 1}
        sf_dist, sf_total, _ = analytics_service.build_zero_filled_peak_hours(sf_counts)
        assert sf_total == 2
        assert sf_dist[2].confirmed_bookings == 0

        # 2. Fall back 2025-11-02 in America/New_York (01:00-02:00 occurs twice: EDT fold=0, EST fold=1)
        _, _, ws_fb, we_fb = analytics_service.resolve_local_date_window_utc(
            "America/New_York", 1, datetime(2025, 11, 2, 15, 0, 0, tzinfo=timezone.utc)
        )
        fb_bookings = [
            # 05:15Z = 01:15 EDT (first 01:xx hour) -> hour 1
            _BookingStub(
                uuid.uuid4(),
                BookingStatus.CONFIRMED,
                start_time=datetime(2025, 11, 2, 5, 15, 0, tzinfo=timezone.utc),
            ),
            # 06:15Z = 01:15 EST (second 01:xx hour) -> hour 1
            _BookingStub(
                uuid.uuid4(),
                BookingStatus.CONFIRMED,
                start_time=datetime(2025, 11, 2, 6, 15, 0, tzinfo=timezone.utc),
            ),
            # 2025-11-03 04:30Z = 2025-11-02 23:30 EST -> hour 23 (included in 25h day)
            _BookingStub(
                uuid.uuid4(),
                BookingStatus.CONFIRMED,
                start_time=datetime(2025, 11, 3, 4, 30, 0, tzinfo=timezone.utc),
            ),
            # 2025-11-03 05:00Z = 2025-11-03 00:00 EST -> excluded
            _BookingStub(
                uuid.uuid4(),
                BookingStatus.CONFIRMED,
                start_time=datetime(2025, 11, 3, 5, 0, 0, tzinfo=timezone.utc),
            ),
        ]
        fb_counts = analytics_service.aggregate_confirmed_peak_hours(
            fb_bookings, "America/New_York", window_start_utc=ws_fb, window_end_utc=we_fb
        )
        assert fb_counts == {1: 2, 23: 1}
        _, fb_total, fb_peaks = analytics_service.build_zero_filled_peak_hours(fb_counts)
        assert fb_total == 3
        assert fb_peaks == [1]

    @pytest.mark.anyio
    async def test_peak_hours_and_overview_rbac_and_query_guards(self):
        owner_a_id = uuid.uuid4()
        owner_b_id = uuid.uuid4()
        customer_id = uuid.uuid4()
        admin_id = uuid.uuid4()
        fac_id = uuid.uuid4()

        owner_a = User(
            id=owner_a_id,
            email="ownera@example.com",
            hashed_password="x",
            full_name="Owner A",
            role=UserRole.OWNER,
            is_active=True,
        )
        owner_b = User(
            id=owner_b_id,
            email="ownerb@example.com",
            hashed_password="x",
            full_name="Owner B",
            role=UserRole.OWNER,
            is_active=True,
        )
        customer = User(
            id=customer_id,
            email="cust@example.com",
            hashed_password="x",
            full_name="Customer",
            role=UserRole.CUSTOMER,
            is_active=True,
        )
        admin = User(
            id=admin_id,
            email="admin@example.com",
            hashed_password="x",
            full_name="Admin",
            role=UserRole.ADMIN,
            is_active=True,
        )
        facility = Facility(
            id=fac_id,
            owner_id=owner_a_id,
            name="Unit Club",
            slug="unit-club",
            sport_categories=["tennis"],
            timezone="Asia/Kolkata",
            is_active=True,
        )

        class _FakeResult:
            def __init__(self, *, scalar=None, rows=None):
                self._scalar = scalar
                self._rows = rows or []

            def scalar_one_or_none(self):
                return self._scalar

            def all(self):
                return self._rows

        class _HourRow:
            def __init__(self, local_hour: int, confirmed_bookings: int):
                self.local_hour = local_hour
                self.confirmed_bookings = confirmed_bookings

        class _FakeSession:
            def __init__(self, target_facility: Optional[Facility]):
                self._facility = target_facility

            async def execute(self, stmt):
                sql_str = str(stmt)
                if "FROM facilities" in sql_str:
                    return _FakeResult(scalar=self._facility)
                return _FakeResult(rows=[_HourRow(18, 3), _HourRow(9, 1)])

        def _make_client(actor: Optional[User], target_facility: Optional[Facility]):
            test_app = FastAPI()
            test_app.add_exception_handler(ReservaException, reserva_exception_handler)
            test_app.include_router(analytics_router, prefix="/api/v1")

            async def _override_db():
                yield _FakeSession(target_facility)

            test_app.dependency_overrides[get_db] = _override_db
            if actor is not None:
                async def _override_user():
                    return actor

                test_app.dependency_overrides[get_current_user] = _override_user
            return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")

        # 1. Unauthenticated -> 401
        async with _make_client(None, facility) as ac:
            assert (await ac.get(f"/api/v1/analytics/facility/{fac_id}/peak-hours")).status_code == 401

        # 2. Customer -> 403
        async with _make_client(customer, facility) as ac:
            assert (await ac.get(f"/api/v1/analytics/facility/{fac_id}/peak-hours")).status_code == 403

        # 3. Non-owning owner -> 403
        async with _make_client(owner_b, facility) as ac:
            assert (await ac.get(f"/api/v1/analytics/facility/{fac_id}/peak-hours")).status_code == 403

        # 4. Non-existent facility -> 404
        async with _make_client(owner_a, None) as ac:
            assert (await ac.get(f"/api/v1/analytics/facility/{uuid.uuid4()}/peak-hours")).status_code == 404

        # 5. Owning owner & Admin -> 200 with 24 buckets; invalid period_days -> 422
        for actor in (owner_a, admin):
            async with _make_client(actor, facility) as ac:
                res = await ac.get(f"/api/v1/analytics/facility/{fac_id}/peak-hours?period_days=7")
                assert res.status_code == 200
                body = res.json()
                assert body["facility_id"] == str(fac_id)
                assert body["facility_timezone"] == "Asia/Kolkata"
                assert body["period_days"] == 7
                assert body["counted_status"] == "confirmed"
                assert body["total_confirmed_bookings"] == 4
                assert body["peak_hours"] == [18]
                assert len(body["hourly_distribution"]) == 24
                assert body["hourly_distribution"][9]["confirmed_bookings"] == 1
                assert body["hourly_distribution"][18]["confirmed_bookings"] == 3
                assert body["hourly_distribution"][0]["confirmed_bookings"] == 0

                assert (
                    await ac.get(f"/api/v1/analytics/facility/{fac_id}/peak-hours?period_days=0")
                ).status_code == 422
                assert (
                    await ac.get(f"/api/v1/analytics/facility/{fac_id}/overview?period_days=366")
                ).status_code == 422


class TestAdminOverviewAndTenantGrowth:
    """Unit tests for platform-wide admin overview metrics, active users, and tenant growth."""

    def test_empty_state_and_growth_percentage_edge_cases(self):
        curr_s, curr_e, prev_s, prev_e, p_start_u, c_start_u, c_end_u = (
            analytics_service.resolve_platform_comparison_windows_utc(
                period_days=30,
                reference_utc=datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc),
            )
        )
        assert curr_s == date(2026, 11, 4)
        assert curr_e == date(2026, 12, 3)
        assert prev_s == date(2026, 10, 5)
        assert prev_e == date(2026, 11, 3)
        assert (c_end_u - c_start_u) == timedelta(days=30)
        assert (c_start_u - p_start_u) == timedelta(days=30)

        empty_metrics = analytics_service.aggregate_platform_user_and_tenant_metrics(
            [], p_start_u, c_start_u, c_end_u
        )
        assert empty_metrics == {
            "total_users": 0,
            "active_users": 0,
            "total_customers": 0,
            "active_customers": 0,
            "total_owners": 0,
            "active_owners": 0,
            "new_tenants_current_period": 0,
            "new_tenants_previous_period": 0,
            "tenant_growth_delta": 0,
            "tenant_growth_pct": None,
        }

        assert analytics_service.compute_tenant_growth_metrics(0, 0) == (0, None)
        assert analytics_service.compute_tenant_growth_metrics(4, 0) == (4, None)
        assert analytics_service.compute_tenant_growth_metrics(5, 2) == (3, Decimal("150.00"))
        assert analytics_service.compute_tenant_growth_metrics(1, 4) == (-3, Decimal("-75.00"))
        assert analytics_service.compute_tenant_growth_metrics(3, 3) == (0, Decimal("0.00"))

        with pytest.raises(ValidationException):
            analytics_service.compute_tenant_growth_metrics(-1, 0)

    def test_platform_overview_schema_growth_and_active_validation_rules(self):
        base_kwargs = dict(
            total_users=10,
            active_users=7,
            total_customers=6,
            active_customers=4,
            total_owners=3,
            active_owners=2,
            total_facilities=5,
            active_facilities=4,
            total_bookings=20,
            confirmed_bookings=12,
            platform_gmv=Decimal("1250.00"),
            period_days=7,
            period_start_date=date(2026, 11, 27),
            period_end_date=date(2026, 12, 3),
            previous_period_start_date=date(2026, 11, 20),
            previous_period_end_date=date(2026, 11, 26),
            new_tenants_current_period=2,
            new_tenants_previous_period=1,
            tenant_growth_delta=1,
            tenant_growth_pct=Decimal("100.00"),
            new_facilities_current_period=3,
            new_facilities_previous_period=1,
        )
        valid = PlatformOverviewResponse(**base_kwargs)
        assert valid.totals_scope == "all_time"
        assert valid.growth_scope == "trailing_period_days"
        assert valid.period_timezone == "UTC"

        # 1. active_owners cannot exceed total_owners
        with pytest.raises(ValidationError):
            PlatformOverviewResponse(**{**base_kwargs, "active_owners": 4})

        # 2. active_customers + active_owners cannot exceed active_users
        with pytest.raises(ValidationError):
            PlatformOverviewResponse(**{**base_kwargs, "active_customers": 6})

        # 3. new_tenants_current_period + new_tenants_previous_period cannot exceed total_owners
        with pytest.raises(ValidationError):
            PlatformOverviewResponse(
                **{
                    **base_kwargs,
                    "new_tenants_current_period": 3,
                    "new_tenants_previous_period": 1,
                    "tenant_growth_delta": 2,
                }
            )

        # 4. tenant_growth_pct must be None when previous period count is 0
        with pytest.raises(ValidationError):
            PlatformOverviewResponse(
                **{
                    **base_kwargs,
                    "new_tenants_current_period": 2,
                    "new_tenants_previous_period": 0,
                    "tenant_growth_delta": 2,
                    "tenant_growth_pct": Decimal("100.00"),
                }
            )

        # 5. Mismatched tenant_growth_delta rejected
        with pytest.raises(ValidationError):
            PlatformOverviewResponse(**{**base_kwargs, "tenant_growth_delta": 5})

        # 6. Non-contiguous comparison window rejected
        with pytest.raises(ValidationError):
            PlatformOverviewResponse(
                **{**base_kwargs, "previous_period_end_date": date(2026, 11, 25)}
            )

    def test_pure_user_and_tenant_window_classification_boundaries(self):
        ref = datetime(2026, 12, 3, 10, 0, 0, tzinfo=timezone.utc)
        _, _, _, _, p_start, c_start, c_end = (
            analytics_service.resolve_platform_comparison_windows_utc(
                period_days=7, reference_utc=ref
            )
        )
        # c_start = 2026-11-27 00:00Z, c_end = 2026-12-04 00:00Z, p_start = 2026-11-20 00:00Z
        users = [
            # Admin (counts in total_users & active_users, not customers/owners/tenants)
            {"role": UserRole.ADMIN, "is_active": True, "created_at": c_start},
            # Current-period owners: exact start inclusive, before end inclusive, 1 inactive
            {"role": UserRole.OWNER, "is_active": True, "created_at": c_start},
            {"role": UserRole.OWNER, "is_active": False, "created_at": c_end - timedelta(seconds=1)},
            {"role": UserRole.OWNER, "is_active": True, "created_at": c_start + timedelta(days=2)},
            # Previous-period owners: exact prev_start inclusive, 1s before c_start inclusive
            {"role": UserRole.OWNER, "is_active": True, "created_at": p_start},
            {"role": UserRole.OWNER, "is_active": False, "created_at": c_start - timedelta(seconds=1)},
            # Pre-window owner (excluded from both periods, still in total_owners & active_owners)
            {"role": UserRole.OWNER, "is_active": True, "created_at": p_start - timedelta(seconds=1)},
            # Customers inside current period (must NOT count as tenants)
            {"role": UserRole.CUSTOMER, "is_active": True, "created_at": c_start + timedelta(hours=5)},
            {"role": UserRole.CUSTOMER, "is_active": False, "created_at": c_start + timedelta(days=1)},
        ]

        res = analytics_service.aggregate_platform_user_and_tenant_metrics(
            users, p_start, c_start, c_end
        )
        assert res["total_users"] == 9
        assert res["active_users"] == 6
        assert res["total_customers"] == 2
        assert res["active_customers"] == 1
        assert res["total_owners"] == 6
        assert res["active_owners"] == 4
        assert res["new_tenants_current_period"] == 3
        assert res["new_tenants_previous_period"] == 2
        assert res["tenant_growth_delta"] == 1
        assert res["tenant_growth_pct"] == Decimal("50.00")

    @pytest.mark.anyio
    async def test_admin_overview_rbac_and_period_query_guards(self):
        admin_id = uuid.uuid4()
        owner_id = uuid.uuid4()
        cust_id = uuid.uuid4()

        admin_user = User(
            id=admin_id,
            email="adm@example.com",
            hashed_password="x",
            full_name="Admin",
            role=UserRole.ADMIN,
            is_active=True,
        )
        owner_user = User(
            id=owner_id,
            email="own@example.com",
            hashed_password="x",
            full_name="Owner",
            role=UserRole.OWNER,
            is_active=True,
        )
        cust_user = User(
            id=cust_id,
            email="cust@example.com",
            hashed_password="x",
            full_name="Cust",
            role=UserRole.CUSTOMER,
            is_active=True,
        )

        class _Row:
            def __init__(self, **kwargs):
                for k, v in kwargs.items():
                    setattr(self, k, v)

        class _FakeExecResult:
            def __init__(self, *, row=None, scalar=None, scalars_list=None):
                self._row = row
                self._scalar = scalar
                self._scalars_list = scalars_list or []

            def one(self):
                return self._row

            def scalar_one(self):
                return self._scalar

            def scalars(self):
                class _Sc:
                    def __init__(self, items):
                        self._items = items

                    def all(self):
                        return self._items

                return _Sc(self._scalars_list)

        class _FakeAdminSession:
            async def execute(self, stmt):
                sql_str = str(stmt)
                if "FROM users" in sql_str:
                    return _FakeExecResult(
                        row=_Row(
                            total_users=8,
                            active_users=6,
                            total_customers=4,
                            active_customers=3,
                            total_owners=3,
                            active_owners=2,
                            new_tenants_current_period=2,
                            new_tenants_previous_period=1,
                        )
                    )
                if "FROM facilities" in sql_str:
                    return _FakeExecResult(
                        row=_Row(
                            total_facilities=4,
                            active_facilities=3,
                            new_facilities_current_period=2,
                            new_facilities_previous_period=1,
                        )
                    )
                if "FROM bookings" in sql_str:
                    return _FakeExecResult(row=_Row(total_bookings=12, confirmed_bookings=9))
                if "platform_gmv" in sql_str:
                    return _FakeExecResult(scalar=Decimal("540.00"))
                return _FakeExecResult(scalars_list=[])

        def _make_client(actor: Optional[User]):
            test_app = FastAPI()
            test_app.add_exception_handler(ReservaException, reserva_exception_handler)
            test_app.include_router(analytics_router, prefix="/api/v1")

            async def _override_db():
                yield _FakeAdminSession()

            test_app.dependency_overrides[get_db] = _override_db
            if actor is not None:
                async def _override_user():
                    return actor

                test_app.dependency_overrides[get_current_user] = _override_user
            return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")

        async with _make_client(None) as ac:
            assert (await ac.get("/api/v1/analytics/admin/overview")).status_code == 401
        async with _make_client(cust_user) as ac:
            assert (await ac.get("/api/v1/analytics/admin/overview")).status_code == 403
        async with _make_client(owner_user) as ac:
            assert (await ac.get("/api/v1/analytics/admin/overview")).status_code == 403

        async with _make_client(admin_user) as ac:
            res = await ac.get("/api/v1/analytics/admin/overview?period_days=14")
            assert res.status_code == 200
            body = res.json()
            assert body["total_users"] == 8
            assert body["active_users"] == 6
            assert body["active_customers"] == 3
            assert body["active_owners"] == 2
            assert body["new_tenants_current_period"] == 2
            assert body["new_tenants_previous_period"] == 1
            assert body["tenant_growth_delta"] == 1
            assert Decimal(body["tenant_growth_pct"]) == Decimal("100.00")
            assert body["new_facilities_current_period"] == 2
            assert body["new_facilities_previous_period"] == 1
            assert body["period_days"] == 14
            assert body["totals_scope"] == "all_time"
            assert body["growth_scope"] == "trailing_period_days"
            assert Decimal(body["platform_gmv"]) == Decimal("540.00")

            for bad in (0, 366):
                assert (
                    await ac.get(f"/api/v1/analytics/admin/overview?period_days={bad}")
                ).status_code == 422
