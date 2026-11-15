"""
Unit Tests for Timezone Engine & Universal DST Gap/Fold Normalization.
Adheres to RESERVA v2.11 Section 11.9 and Milestone 3 Planning Report.
"""
from datetime import date, time, timedelta, timezone
from zoneinfo import ZoneInfo
import uuid
import pytest

from app.models.operating_hours import OperatingHours
from app.services.timezone_service import (
    find_first_valid_instant_after_gap,
    normalize_local_boundary,
    resolve_facility_operating_window_utc,
)


class TestDSTGapAndFoldNormalization:
    """Tests for universal DST gap binary search and fold boundary selection."""

    def test_unambiguous_valid_local_time(self):
        """Standard day in UTC and Asia/Kolkata evaluates without modification."""
        tz_ist = ZoneInfo("Asia/Kolkata")
        target_date = date(2025, 6, 15)
        target_time = time(10, 0, 0)

        dt_norm = normalize_local_boundary(target_date, target_time, tz_ist, is_opening=True)
        assert dt_norm.year == 2025
        assert dt_norm.month == 6
        assert dt_norm.day == 15
        assert dt_norm.hour == 10
        assert dt_norm.minute == 0
        assert dt_norm.utcoffset() == timedelta(hours=5, minutes=30)

    def test_spring_forward_60m_gap_new_york(self):
        """America/New_York on 2025-03-09: clocks jump from 01:59:59 EST to 03:00:00 EDT."""
        tz = ZoneInfo("America/New_York")
        target_date = date(2025, 3, 9)
        # 02:30:00 does not physically exist in New York on this day
        target_time = time(2, 30, 0)

        dt_norm = normalize_local_boundary(target_date, target_time, tz, is_opening=True)
        # Must normalize to exact first valid physical second post-gap: 03:00:00 EDT (07:00:00 UTC)
        assert dt_norm.hour == 3
        assert dt_norm.minute == 0
        assert dt_norm.second == 0
        assert dt_norm.utcoffset() == timedelta(hours=-4)
        assert dt_norm.astimezone(timezone.utc).hour == 7

    def test_spring_forward_30m_gap_lord_howe(self):
        """Australia/Lord_Howe on 2025-10-05: clocks jump from 01:59:59 +10:30 to 02:30:00 +11:00."""
        tz = ZoneInfo("Australia/Lord_Howe")
        target_date = date(2025, 10, 5)
        # 02:15:00 does not physically exist (30-minute skip)
        target_time = time(2, 15, 0)

        dt_norm = normalize_local_boundary(target_date, target_time, tz, is_opening=True)
        # Must normalize to exact first valid physical second: 02:30:00 +11:00
        assert dt_norm.hour == 2
        assert dt_norm.minute == 30
        assert dt_norm.second == 0
        assert dt_norm.utcoffset() == timedelta(hours=11)
        assert dt_norm.astimezone(timezone.utc).hour == 15
        assert dt_norm.astimezone(timezone.utc).minute == 30

    def test_spring_forward_chatham_transition(self):
        """Pacific/Chatham on 2025-09-28: clocks jump from 02:44:59 +12:45 to 03:45:00 +13:45."""
        tz = ZoneInfo("Pacific/Chatham")
        target_date = date(2025, 9, 28)
        # 03:00:00 does not exist in Chatham
        target_time = time(3, 0, 0)

        dt_norm = normalize_local_boundary(target_date, target_time, tz, is_opening=True)
        # Must normalize to exact first valid physical second: 03:45:00 +13:45 (14:00:00 UTC prev day)
        assert dt_norm.hour == 3
        assert dt_norm.minute == 45
        assert dt_norm.second == 0
        assert dt_norm.utcoffset() == timedelta(hours=13, minutes=45)
        assert dt_norm.astimezone(timezone.utc).hour == 14
        assert dt_norm.astimezone(timezone.utc).minute == 0

    def test_fall_back_60m_fold_selection(self):
        """America/New_York on 2025-11-02: repeated hour 01:00 to 02:00."""
        tz = ZoneInfo("America/New_York")
        target_date = date(2025, 11, 2)
        target_time = time(1, 30, 0)

        # Opening boundary uses fold=0 (earlier daylight instant: 05:30 UTC)
        open_dt = normalize_local_boundary(target_date, target_time, tz, is_opening=True)
        assert open_dt.fold == 0
        assert open_dt.utcoffset() == timedelta(hours=-4)
        assert open_dt.astimezone(timezone.utc).hour == 5
        assert open_dt.astimezone(timezone.utc).minute == 30

        # Closing boundary uses fold=1 (later standard instant: 06:30 UTC)
        close_dt = normalize_local_boundary(target_date, target_time, tz, is_opening=False)
        assert close_dt.fold == 1
        assert close_dt.utcoffset() == timedelta(hours=-5)
        assert close_dt.astimezone(timezone.utc).hour == 6
        assert close_dt.astimezone(timezone.utc).minute == 30


class TestOperatingWindowResolution:
    """Tests for resolve_facility_operating_window_utc across all four modes."""

    def test_mode_1_closed_schedule_returns_none(self):
        """Mode 1: Closed schedule returns None."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=6,
            is_closed=True,
            is_24_hours=False,
            open_time=None,
            close_time=None,
        )
        window = resolve_facility_operating_window_utc(date(2025, 6, 15), op_hours, "UTC")
        assert window is None

    def test_mode_2_24h_continuous_standard_day(self):
        """Mode 2 on standard day yields exactly 24 physical hours (86,400s)."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=2,
            is_closed=False,
            is_24_hours=True,
            open_time=None,
            close_time=None,
        )
        start_utc, end_utc = resolve_facility_operating_window_utc(date(2025, 6, 18), op_hours, "America/New_York")
        diff = (end_utc - start_utc).total_seconds()
        assert diff == 86400  # Exactly 24 hours

    def test_mode_2_24h_continuous_spring_forward_day(self):
        """Mode 2 on spring-forward 23h day yields exactly 23 physical hours (82,800s)."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=6,
            is_closed=False,
            is_24_hours=True,
            open_time=None,
            close_time=None,
        )
        start_utc, end_utc = resolve_facility_operating_window_utc(date(2025, 3, 9), op_hours, "America/New_York")
        diff = (end_utc - start_utc).total_seconds()
        assert diff == 82800  # Exactly 23 hours

    def test_mode_2_24h_continuous_fall_back_day(self):
        """Mode 2 on fall-back 25h day yields exactly 25 physical hours (90,000s)."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=6,
            is_closed=False,
            is_24_hours=True,
            open_time=None,
            close_time=None,
        )
        start_utc, end_utc = resolve_facility_operating_window_utc(date(2025, 11, 2), op_hours, "America/New_York")
        diff = (end_utc - start_utc).total_seconds()
        assert diff == 90000  # Exactly 25 hours

    def test_mode_3_daytime_schedule(self):
        """Mode 3: 08:00:00 to 22:00:00 daytime window yields 14 physical hours."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(8, 0, 0),
            close_time=time(22, 0, 0),
        )
        start_utc, end_utc = resolve_facility_operating_window_utc(date(2025, 6, 16), op_hours, "UTC")
        assert (end_utc - start_utc).total_seconds() == 14 * 3600

    def test_mode_4_overnight_schedule(self):
        """Mode 4: 18:00:00 to 02:00:00 overnight schedule spans calendar midnight (8 hours)."""
        op_hours = OperatingHours(
            id=uuid.uuid4(),
            facility_id=uuid.uuid4(),
            day_of_week=4,
            is_closed=False,
            is_24_hours=False,
            open_time=time(18, 0, 0),
            close_time=time(2, 0, 0),
        )
        start_utc, end_utc = resolve_facility_operating_window_utc(date(2025, 6, 20), op_hours, "UTC")
        assert (end_utc - start_utc).total_seconds() == 8 * 3600
        assert start_utc.day == 20
        assert end_utc.day == 21

