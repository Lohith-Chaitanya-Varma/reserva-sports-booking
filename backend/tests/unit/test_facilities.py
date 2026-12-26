"""
Unit tests for Facility, Resource, and Operating Hours schema validation and domain logic.
Tests run completely in-memory without database dependencies.
"""
import pytest
from datetime import time
from pydantic import ValidationError
from app.services.facility_service import generate_facility_slug
from app.schemas.facility import FacilityCreate, FacilityUpdate
from app.schemas.resource import ResourceCreate, ResourceUpdate
from app.schemas.operating_hours import OperatingHoursEntry, OperatingHoursUpdate


class TestSlugGeneration:
    def test_basic_slug_derivation(self):
        slug = generate_facility_slug("Central Sports Arena")
        assert slug.startswith("central-sports-arena-")
        suffix = slug.split("-")[-1]
        assert len(suffix) == 6
        int(suffix, 16)  # Verifies hexadecimal

    def test_special_characters_sanitization(self):
        slug = generate_facility_slug("St. Mary's & Co. Gym @ Downtown!!!")
        assert slug.startswith("st-mary-s-co-gym-downtown-")
        assert "!" not in slug
        assert "@" not in slug

    def test_empty_or_whitespace_name(self):
        slug = generate_facility_slug("   ")
        assert slug.startswith("facility-")

    def test_uniqueness_across_invocations(self):
        slug1 = generate_facility_slug("Club")
        slug2 = generate_facility_slug("Club")
        assert slug1 != slug2


class TestTimezoneValidation:
    def test_valid_iana_timezones(self):
        valid_zones = ["Asia/Kolkata", "America/New_York", "Europe/London", "UTC", "Australia/Sydney"]
        for tz in valid_zones:
            facility = FacilityCreate(
                name="Test Facility",
                sport_categories=["badminton"],
                timezone=tz,
                hold_duration_minutes=10,
            )
            assert facility.timezone == tz

    def test_invalid_iana_timezone_rejected(self):
        with pytest.raises(ValidationError) as exc:
            FacilityCreate(
                name="Test Facility",
                sport_categories=["badminton"],
                timezone="Invalid/Timezone_Name",
            )
        assert "not a valid IANA timezone" in str(exc.value)

    def test_hold_duration_bounds(self):
        # 5 is minimum
        FacilityCreate(name="F", sport_categories=["tennis"], hold_duration_minutes=5)
        # 60 is maximum
        FacilityCreate(name="F", sport_categories=["tennis"], hold_duration_minutes=60)

        # < 5 rejected
        with pytest.raises(ValidationError):
            FacilityCreate(name="F", sport_categories=["tennis"], hold_duration_minutes=4)

        # > 60 rejected
        with pytest.raises(ValidationError):
            FacilityCreate(name="F", sport_categories=["tennis"], hold_duration_minutes=61)

    def test_sport_categories_normalization(self):
        facility = FacilityCreate(
            name="F",
            sport_categories=[" Badminton ", "BADMINTON", "tennis"],
        )
        assert facility.sport_categories == ["badminton", "tennis"]


class TestOperatingHoursValidation:
    def test_mode_1_closed_all_day_valid(self):
        entry = OperatingHoursEntry(
            day_of_week=6,
            is_closed=True,
            is_24_hours=False,
            open_time=None,
            close_time=None,
        )
        assert entry.is_closed is True
        assert entry.open_time is None

    def test_mode_2_24_hours_continuous_valid(self):
        entry = OperatingHoursEntry(
            day_of_week=5,
            is_closed=False,
            is_24_hours=True,
            open_time=None,
            close_time=None,
        )
        assert entry.is_24_hours is True
        assert entry.open_time is None

    def test_mode_3_daytime_schedule_valid(self):
        entry = OperatingHoursEntry(
            day_of_week=0,
            is_closed=False,
            is_24_hours=False,
            open_time=time(8, 0),
            close_time=time(22, 0),
        )
        assert entry.open_time == time(8, 0)
        assert entry.close_time == time(22, 0)

    def test_mode_4_overnight_schedule_valid(self):
        entry = OperatingHoursEntry(
            day_of_week=4,
            is_closed=False,
            is_24_hours=False,
            open_time=time(19, 0),
            close_time=time(2, 0),
        )
        assert entry.open_time == time(19, 0)
        assert entry.close_time == time(2, 0)

    def test_zero_duration_schedule_rejected(self):
        with pytest.raises(ValidationError) as exc:
            OperatingHoursEntry(
                day_of_week=0,
                is_closed=False,
                is_24_hours=False,
                open_time=time(8, 0),
                close_time=time(8, 0),
            )
        assert "zero-duration window prohibited" in str(exc.value)

    def test_conflicting_mode_flags_rejected(self):
        with pytest.raises(ValidationError) as exc:
            OperatingHoursEntry(
                day_of_week=0,
                is_closed=True,
                is_24_hours=True,
                open_time=None,
                close_time=None,
            )
        assert "cannot be both closed and 24 hours" in str(exc.value)

    def test_24_hours_with_dangling_times_rejected(self):
        with pytest.raises(ValidationError) as exc:
            OperatingHoursEntry(
                day_of_week=0,
                is_closed=False,
                is_24_hours=True,
                open_time=time(0, 0),
                close_time=time(23, 59),
            )
        assert "must be null when is_24_hours is true" in str(exc.value)

    def test_closed_with_dangling_times_rejected(self):
        with pytest.raises(ValidationError) as exc:
            OperatingHoursEntry(
                day_of_week=0,
                is_closed=True,
                is_24_hours=False,
                open_time=time(8, 0),
                close_time=None,
            )
        assert "must be null when is_closed is true" in str(exc.value)

    def test_open_with_missing_times_rejected(self):
        with pytest.raises(ValidationError) as exc:
            OperatingHoursEntry(
                day_of_week=0,
                is_closed=False,
                is_24_hours=False,
                open_time=time(8, 0),
                close_time=None,
            )
        assert "Both open_time and close_time must be provided" in str(exc.value)

    def test_full_week_update_valid(self):
        hours = [
            OperatingHoursEntry(day_of_week=i, is_closed=False, open_time=time(8, 0), close_time=time(22, 0))
            for i in range(5)
        ] + [
            OperatingHoursEntry(day_of_week=5, is_closed=False, is_24_hours=True),
            OperatingHoursEntry(day_of_week=6, is_closed=True),
        ]
        update = OperatingHoursUpdate(hours=hours)
        assert len(update.hours) == 7

    def test_full_week_missing_day_rejected(self):
        hours = [
            OperatingHoursEntry(day_of_week=i, is_closed=False, open_time=time(8, 0), close_time=time(22, 0))
            for i in range(6)  # Only 6 days
        ]
        with pytest.raises(ValidationError):
            OperatingHoursUpdate(hours=hours)

    def test_full_week_duplicate_day_rejected(self):
        hours = [
            OperatingHoursEntry(day_of_week=i, is_closed=False, open_time=time(8, 0), close_time=time(22, 0))
            for i in range(6)
        ] + [
            OperatingHoursEntry(day_of_week=0, is_closed=True)  # Duplicate day 0
        ]
        with pytest.raises(ValidationError) as exc:
            OperatingHoursUpdate(hours=hours)
        assert "exactly 7 distinct days" in str(exc.value)


class TestResourceValidation:
    def test_valid_resource(self):
        res = ResourceCreate(
            name="Court 1",
            sport_type="badminton",
            capacity=4,
            slot_duration_minutes=60,
        )
        assert res.capacity == 4
        assert res.slot_duration_minutes == 60

    def test_capacity_must_be_positive(self):
        with pytest.raises(ValidationError):
            ResourceCreate(name="Court 1", sport_type="badminton", capacity=0)

    def test_slot_duration_must_be_positive(self):
        with pytest.raises(ValidationError):
            ResourceCreate(name="Court 1", sport_type="badminton", slot_duration_minutes=0)


class TestActivationUpdateValidation:
    def test_facility_update_is_active_accepts_bool_and_rejects_null(self):
        assert FacilityUpdate(is_active=True).is_active is True
        assert FacilityUpdate(is_active=False).is_active is False
        assert FacilityUpdate(name="Renamed").is_active is None

        with pytest.raises(ValidationError) as exc:
            FacilityUpdate(is_active=None)
        assert "is_active cannot be null" in str(exc.value)

    def test_resource_update_is_active_accepts_bool_and_rejects_null(self):
        assert ResourceUpdate(is_active=True).is_active is True
        assert ResourceUpdate(is_active=False).is_active is False
        assert ResourceUpdate(name="Renamed").is_active is None

        with pytest.raises(ValidationError) as exc:
            ResourceUpdate(is_active=None)
        assert "is_active cannot be null" in str(exc.value)

