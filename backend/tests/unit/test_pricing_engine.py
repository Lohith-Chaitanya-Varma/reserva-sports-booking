"""
Unit Tests for Dynamic Pricing Engine.
Adheres to RESERVA v2.11 Section 7.6 and Milestone 3 Planning Report.
"""
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import pytest

from app.core.exceptions import ValidationException
from app.models.pricing_rule import PricingRule
from app.services.pricing_service import (
    calculate_slot_price,
    calculate_specificity_score,
    matches_rule,
)


@pytest.fixture
def resource_id():
    return uuid.uuid4()


@pytest.fixture
def tz_utc():
    return ZoneInfo("UTC")


class TestPricingCalculations:
    """Tests for slot price scaling and quantization."""

    def test_base_rate_proportional_duration(self, resource_id, tz_utc):
        """Calculates exact proportional slot price based on slot duration."""
        rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Base $60/hr",
            price_per_hour=Decimal("60.00"),
            priority=0,
            updated_at=datetime.now(timezone.utc),
        )
        slot_start = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)

        # 60-minute duration -> $60.00
        p60, r = calculate_slot_price([rule], slot_start, tz_utc, 60)
        assert p60 == Decimal("60.00")

        # 30-minute duration -> $30.00
        p30, _ = calculate_slot_price([rule], slot_start, tz_utc, 30)
        assert p30 == Decimal("30.00")

        # 45-minute duration -> $45.00
        p45, _ = calculate_slot_price([rule], slot_start, tz_utc, 45)
        assert p45 == Decimal("45.00")

        # 90-minute duration -> $90.00
        p90, _ = calculate_slot_price([rule], slot_start, tz_utc, 90)
        assert p90 == Decimal("90.00")


class TestPricingPriorityAndTieBreaking:
    """Tests for multi-tier rule matching, priority overrides, and specificity tie-breakers."""

    def test_priority_override_beats_base_rule(self, resource_id, tz_utc):
        """Higher priority rule overrides lower priority rule during peak hours."""
        base_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Base $40",
            price_per_hour=Decimal("40.00"),
            priority=0,
            updated_at=datetime.now(timezone.utc),
        )
        peak_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Peak $80",
            price_per_hour=Decimal("80.00"),
            priority=10,
            start_time=time(18, 0, 0),
            end_time=time(22, 0, 0),
            updated_at=datetime.now(timezone.utc),
        )

        rules = [base_rule, peak_rule]

        # 1. Slot at 14:00 (non-peak) -> matches base_rule only ($40)
        p_day, r_day = calculate_slot_price(rules, datetime(2025, 6, 15, 14, 0, 0, tzinfo=timezone.utc), tz_utc, 60)
        assert p_day == Decimal("40.00")
        assert r_day.id == base_rule.id

        # 2. Slot at 19:00 (peak) -> matches both; peak_rule (priority 10) wins ($80)
        p_peak, r_peak = calculate_slot_price(rules, datetime(2025, 6, 15, 19, 0, 0, tzinfo=timezone.utc), tz_utc, 60)
        assert p_peak == Decimal("80.00")
        assert r_peak.id == peak_rule.id

    def test_equal_priority_time_specificity_tie_breaker(self, resource_id, tz_utc):
        """When priorities are equal, time-windowed rule beats all-day rule."""
        now = datetime.now(timezone.utc)
        all_day_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="General Weekend $50",
            price_per_hour=Decimal("50.00"),
            priority=5,
            applies_to_days=[5, 6],  # Saturday, Sunday
            updated_at=now,
        )
        time_specific_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Weekend Evening Peak $75",
            price_per_hour=Decimal("75.00"),
            priority=5,  # Same priority!
            applies_to_days=[5, 6],
            start_time=time(18, 0, 0),
            end_time=time(22, 0, 0),
            updated_at=now,
        )

        rules = [all_day_rule, time_specific_rule]

        # Sunday 19:00 UTC -> time_specific_rule has higher specificity (has_time * 4) and wins
        slot = datetime(2025, 6, 15, 19, 0, 0, tzinfo=timezone.utc)  # June 15, 2025 is Sunday
        price, winning = calculate_slot_price(rules, slot, tz_utc, 60)
        assert price == Decimal("75.00")
        assert winning.id == time_specific_rule.id

    def test_equal_priority_and_specificity_recency_tie_breaker(self, resource_id, tz_utc):
        """When priority and specificity are identical, more recently updated rule wins."""
        t1 = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

        older_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Older Rule $50",
            price_per_hour=Decimal("50.00"),
            priority=10,
            updated_at=t1,
        )
        newer_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Newer Rule $65",
            price_per_hour=Decimal("65.00"),
            priority=10,
            updated_at=t2,
        )

        rules = [older_rule, newer_rule]
        slot = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
        price, winning = calculate_slot_price(rules, slot, tz_utc, 60)
        assert price == Decimal("65.00")
        assert winning.id == newer_rule.id


class TestOvernightPricingAndRejection:
    """Tests for overnight time window matching and missing rule handling."""

    def test_overnight_pricing_window(self, resource_id, tz_utc):
        """Overnight pricing rule (22:00 to 04:00) matches late evening and early morning."""
        overnight_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="Night Owl $35",
            price_per_hour=Decimal("35.00"),
            priority=10,
            start_time=time(22, 0, 0),
            end_time=time(4, 0, 0),
            updated_at=datetime.now(timezone.utc),
        )

        # 23:00 -> matches (>= 22:00)
        assert matches_rule(overnight_rule, datetime(2025, 6, 15, 23, 0, 0, tzinfo=timezone.utc)) is True

        # 02:00 -> matches (< 04:00)
        assert matches_rule(overnight_rule, datetime(2025, 6, 16, 2, 0, 0, tzinfo=timezone.utc)) is True

        # 05:00 -> does not match
        assert matches_rule(overnight_rule, datetime(2025, 6, 16, 5, 0, 0, tzinfo=timezone.utc)) is False

        # 14:00 -> does not match
        assert matches_rule(overnight_rule, datetime(2025, 6, 15, 14, 0, 0, tzinfo=timezone.utc)) is False

    def test_date_validity_bounds(self, resource_id, tz_utc):
        """Promotional rule valid only between June 1 and June 30."""
        promo_rule = PricingRule(
            id=uuid.uuid4(),
            resource_id=resource_id,
            name="June Promo",
            price_per_hour=Decimal("30.00"),
            valid_from=date(2025, 6, 1),
            valid_until=date(2025, 6, 30),
            priority=5,
            updated_at=datetime.now(timezone.utc),
        )

        # June 15 -> matches
        assert matches_rule(promo_rule, datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)) is True

        # May 31 -> outside range
        assert matches_rule(promo_rule, datetime(2025, 5, 31, 10, 0, 0, tzinfo=timezone.utc)) is False

        # July 1 -> outside range
        assert matches_rule(promo_rule, datetime(2025, 7, 1, 10, 0, 0, tzinfo=timezone.utc)) is False

    def test_unpriced_resource_raises_validation_exception(self, tz_utc):
        """If no pricing rule matches, engine raises ValidationException (HTTP 422)."""
        slot = datetime(2025, 6, 15, 10, 0, 0, tzinfo=timezone.utc)
        with pytest.raises(ValidationException) as exc:
            calculate_slot_price([], slot, tz_utc, 60)
        assert "no active pricing rule configured" in str(exc.value.message)

