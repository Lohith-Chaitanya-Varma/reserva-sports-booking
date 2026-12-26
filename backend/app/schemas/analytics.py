"""
Analytics Pydantic v2 schemas adhering to RESERVA v2.11 Section 10 and M5 Phase 4 Plan v2.3.
"""
import datetime as _dt
from decimal import Decimal
from typing import List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FacilityTrendsQuery(BaseModel):
    """Query validation schema for facility trailing calendar-window analytics."""

    model_config = ConfigDict(extra="forbid")

    period_days: int = Field(
        default=30,
        ge=1,
        le=365,
        description="Number of trailing facility-local calendar days (1 to 365, default 30).",
    )


class FacilityPeakHoursQuery(FacilityTrendsQuery):
    """Query validation schema for facility 24-hour peak-hour distribution."""


class FacilityOverviewResponse(BaseModel):
    """
    Facility-level booking totals, verified payment revenue, and trailing-window utilisation summary.

    Period semantics:
    - Lifetime summary totals (`total_bookings`, `confirmed_bookings`, `cancelled_bookings`,
      `total_revenue`, `total_booking_hours`) are aggregated across all time (`totals_scope="all_time"`).
    - `utilisation_rate` is aggregated strictly over the trailing `period_days` facility-local
      calendar window `[utilisation_window_start_date, utilisation_window_end_date]`
      (`utilisation_scope="trailing_period_days"`).
    """

    model_config = ConfigDict(from_attributes=True)

    facility_id: uuid.UUID
    facility_name: str
    facility_timezone: str
    total_bookings: int = Field(
        ...,
        ge=0,
        description="All-time count of bookings across all statuses for this facility.",
    )
    confirmed_bookings: int = Field(
        ...,
        ge=0,
        description="All-time count of CONFIRMED bookings for this facility.",
    )
    cancelled_bookings: int = Field(
        ...,
        ge=0,
        description="All-time count of CANCELLED bookings for this facility.",
    )
    total_revenue: Decimal = Field(
        ...,
        ge=Decimal("0.00"),
        description="All-time verified revenue from PaymentStatus.SUCCEEDED payments with non-null processed_at.",
    )
    total_booking_hours: Decimal = Field(
        ...,
        ge=Decimal("0.00"),
        description="All-time confirmed booking duration in hours.",
    )
    utilisation_rate: Decimal = Field(
        ...,
        ge=Decimal("0.0000"),
        le=Decimal("1.0000"),
        description="Confirmed booking utilisation ratio [0.0000, 1.0000] over the trailing period_days local window.",
    )
    period_days: int = Field(
        default=30,
        ge=1,
        le=365,
        description="Trailing facility-local calendar day window used for utilisation_rate (default 30).",
    )
    totals_scope: Literal["all_time"] = Field(
        default="all_time",
        description="Aggregation scope for lifetime summary fields (bookings, revenue, booking hours).",
    )
    utilisation_scope: Literal["trailing_period_days"] = Field(
        default="trailing_period_days",
        description="Aggregation scope for utilisation_rate.",
    )
    utilisation_window_start_date: Optional[_dt.date] = Field(
        default=None,
        description="Inclusive facility-local start date for the trailing period_days utilisation window.",
    )
    utilisation_window_end_date: Optional[_dt.date] = Field(
        default=None,
        description="Inclusive facility-local end date for the trailing period_days utilisation window.",
    )

    @model_validator(mode="after")
    def validate_booking_counts(self) -> "FacilityOverviewResponse":
        if self.confirmed_bookings + self.cancelled_bookings > self.total_bookings:
            raise ValueError(
                "Sum of confirmed_bookings and cancelled_bookings cannot exceed total_bookings."
            )
        if (self.utilisation_window_start_date is None) != (
            self.utilisation_window_end_date is None
        ):
            raise ValueError(
                "utilisation_window_start_date and utilisation_window_end_date must either both be set or both be None."
            )
        if (
            self.utilisation_window_start_date is not None
            and self.utilisation_window_end_date is not None
        ):
            span_days = (
                self.utilisation_window_end_date - self.utilisation_window_start_date
            ).days + 1
            if span_days != self.period_days:
                raise ValueError(
                    "utilisation_window_start_date and utilisation_window_end_date span must equal period_days."
                )
        return self


class DailyTrendPoint(BaseModel):
    """Single facility-local calendar day analytics point."""

    model_config = ConfigDict(from_attributes=True)

    date: _dt.date
    booking_count: int = Field(..., ge=0)
    confirmed_bookings: int = Field(..., ge=0)
    daily_revenue: Decimal = Field(..., ge=Decimal("0.00"))

    @model_validator(mode="after")
    def validate_confirmed_within_total(self) -> "DailyTrendPoint":
        if self.confirmed_bookings > self.booking_count:
            raise ValueError("confirmed_bookings cannot exceed booking_count for a given date.")
        return self


class FacilityTrendsResponse(BaseModel):
    """Continuous zero-filled daily booking and payment-settled revenue trends."""

    model_config = ConfigDict(from_attributes=True)

    facility_id: uuid.UUID
    facility_timezone: str
    period_days: int = Field(..., ge=1, le=365)
    trends: List[DailyTrendPoint] = Field(default_factory=list)


class PeakHourBucket(BaseModel):
    """Single facility-local hour bucket (0 through 23) for peak-hour booking distribution."""

    model_config = ConfigDict(from_attributes=True)

    hour: int = Field(..., ge=0, le=23, description="Facility-local hour of day (0..23).")
    confirmed_bookings: int = Field(
        ...,
        ge=0,
        description="Count of CONFIRMED bookings starting within this facility-local hour.",
    )


class FacilityPeakHoursResponse(BaseModel):
    """
    24-hour confirmed booking distribution in the facility's IANA timezone.

    Status inclusion rule:
    - Counts strictly `BookingStatus.CONFIRMED` bookings whose start instant falls within
      the trailing `period_days` facility-local window, grouped by facility-local hour (0..23).
    - Pending (`pending_hold`, `pending_payment`) and non-fulfilled (`cancelled`, `expired`,
      `payment_failed`) statuses are excluded.
    """

    model_config = ConfigDict(from_attributes=True)

    facility_id: uuid.UUID
    facility_timezone: str
    period_days: int = Field(..., ge=1, le=365)
    period_start_date: _dt.date
    period_end_date: _dt.date
    counted_status: Literal["confirmed"] = Field(
        default="confirmed",
        description="Booking status included in hourly counts; all other statuses are excluded.",
    )
    total_confirmed_bookings: int = Field(..., ge=0)
    peak_hours: List[int] = Field(
        default_factory=list,
        description="Ascending list of facility-local hour(s) with maximum confirmed_bookings (empty if 0 total).",
    )
    hourly_distribution: List[PeakHourBucket] = Field(
        ...,
        description="Exactly 24 zero-filled hourly buckets ordered 0 through 23.",
    )

    @model_validator(mode="after")
    def validate_peak_hours_distribution(self) -> "FacilityPeakHoursResponse":
        span_days = (self.period_end_date - self.period_start_date).days + 1
        if span_days != self.period_days:
            raise ValueError(
                "period_start_date and period_end_date span must equal period_days."
            )

        hours = [bucket.hour for bucket in self.hourly_distribution]
        if hours != list(range(24)):
            raise ValueError(
                "hourly_distribution must contain exactly 24 buckets ordered from hour 0 to 23."
            )

        bucket_sum = sum(bucket.confirmed_bookings for bucket in self.hourly_distribution)
        if bucket_sum != self.total_confirmed_bookings:
            raise ValueError(
                "total_confirmed_bookings must equal the sum of confirmed_bookings across all 24 hourly buckets."
            )

        if self.total_confirmed_bookings == 0:
            if self.peak_hours:
                raise ValueError(
                    "peak_hours must be empty when total_confirmed_bookings is 0."
                )
        else:
            max_count = max(bucket.confirmed_bookings for bucket in self.hourly_distribution)
            expected_peaks = [
                bucket.hour
                for bucket in self.hourly_distribution
                if bucket.confirmed_bookings == max_count
            ]
            if self.peak_hours != expected_peaks:
                raise ValueError(
                    "peak_hours must match the sorted hour(s) achieving maximum confirmed_bookings."
                )

        return self


class PlatformOverviewResponse(BaseModel):
    """
    Platform-wide cross-tenant metrics for administrators (`FR-ADM-03`).

    Period semantics:
    - Platform totals (`total_users`, `active_users`, `total_customers`, `active_customers`,
      `total_owners`, `active_owners`, `total_facilities`, `active_facilities`,
      `total_bookings`, `confirmed_bookings`, `platform_gmv`) reflect current/all-time
      platform state (`totals_scope="all_time"`).
    - Growth metrics (`new_tenants_current_period`, `new_tenants_previous_period`,
      `tenant_growth_delta`, `tenant_growth_pct`, `new_facilities_current_period`,
      `new_facilities_previous_period`) compare the trailing `period_days` UTC calendar
      window `[period_start_date, period_end_date]` against the immediately preceding
      `period_days` UTC window `[previous_period_start_date, previous_period_end_date]`
      (`growth_scope="trailing_period_days"`).
    """

    model_config = ConfigDict(from_attributes=True)

    total_users: int = Field(
        ...,
        ge=0,
        description="Total registered user accounts across all roles (all-time).",
    )
    active_users: int = Field(
        ...,
        ge=0,
        description="Total user accounts across all roles where is_active is True.",
    )
    total_customers: int = Field(
        ...,
        ge=0,
        description="Total customer accounts (role='customer').",
    )
    active_customers: int = Field(
        default=0,
        ge=0,
        description="Customer accounts where is_active is True.",
    )
    total_owners: int = Field(
        ...,
        ge=0,
        description="Total facility owner/tenant accounts (role='owner').",
    )
    active_owners: int = Field(
        default=0,
        ge=0,
        description="Facility owner/tenant accounts where is_active is True.",
    )
    total_facilities: int = Field(
        ...,
        ge=0,
        description="Total registered facilities across all owners (all-time).",
    )
    active_facilities: int = Field(
        ...,
        ge=0,
        description="Facilities where is_active is True.",
    )
    total_bookings: int = Field(
        ...,
        ge=0,
        description="Total bookings across all statuses and tenants (all-time).",
    )
    confirmed_bookings: int = Field(
        ...,
        ge=0,
        description="Total CONFIRMED bookings across all tenants (all-time).",
    )
    platform_gmv: Decimal = Field(
        ...,
        ge=Decimal("0.00"),
        description="All-time verified gross merchandise value from PaymentStatus.SUCCEEDED payments with non-null processed_at.",
    )
    period_days: int = Field(
        default=30,
        ge=1,
        le=365,
        description="Trailing UTC calendar day window used for tenant and facility growth comparison (1 to 365, default 30).",
    )
    period_timezone: Literal["UTC"] = Field(
        default="UTC",
        description="Calendar timezone used to compute platform-wide comparison windows.",
    )
    totals_scope: Literal["all_time"] = Field(
        default="all_time",
        description="Scope for platform-wide total and active snapshot counts and platform_gmv.",
    )
    growth_scope: Literal["trailing_period_days"] = Field(
        default="trailing_period_days",
        description="Scope for tenant and facility growth metrics.",
    )
    period_start_date: Optional[_dt.date] = Field(
        default=None,
        description="Inclusive UTC start calendar date for the current trailing period_days window.",
    )
    period_end_date: Optional[_dt.date] = Field(
        default=None,
        description="Inclusive UTC end calendar date for the current trailing period_days window.",
    )
    previous_period_start_date: Optional[_dt.date] = Field(
        default=None,
        description="Inclusive UTC start calendar date for the preceding equivalent period_days window.",
    )
    previous_period_end_date: Optional[_dt.date] = Field(
        default=None,
        description="Inclusive UTC end calendar date for the preceding equivalent period_days window.",
    )
    new_tenants_current_period: int = Field(
        default=0,
        ge=0,
        description="Newly created owner/tenant accounts (role='owner') with created_at in the current period_days UTC window.",
    )
    new_tenants_previous_period: int = Field(
        default=0,
        ge=0,
        description="Newly created owner/tenant accounts (role='owner') with created_at in the preceding equivalent UTC window.",
    )
    tenant_growth_delta: int = Field(
        default=0,
        description="Net change in new tenant accounts: new_tenants_current_period - new_tenants_previous_period.",
    )
    tenant_growth_pct: Optional[Decimal] = Field(
        default=None,
        description="Percentage change in new tenant accounts vs. preceding period (rounded to 2 decimal places), or None when previous period count is 0.",
    )
    new_facilities_current_period: int = Field(
        default=0,
        ge=0,
        description="Newly created facilities with created_at in the current period_days UTC window.",
    )
    new_facilities_previous_period: int = Field(
        default=0,
        ge=0,
        description="Newly created facilities with created_at in the preceding equivalent UTC window.",
    )

    @model_validator(mode="after")
    def validate_platform_counts(self) -> "PlatformOverviewResponse":
        if self.active_users > self.total_users:
            raise ValueError("active_users cannot exceed total_users.")
        if self.total_customers + self.total_owners > self.total_users:
            raise ValueError("Sum of total_customers and total_owners cannot exceed total_users.")
        if self.active_customers > self.total_customers:
            raise ValueError("active_customers cannot exceed total_customers.")
        if self.active_owners > self.total_owners:
            raise ValueError("active_owners cannot exceed total_owners.")
        if self.active_customers + self.active_owners > self.active_users:
            raise ValueError(
                "Sum of active_customers and active_owners cannot exceed active_users."
            )
        if self.active_facilities > self.total_facilities:
            raise ValueError("active_facilities cannot exceed total_facilities.")
        if self.confirmed_bookings > self.total_bookings:
            raise ValueError("confirmed_bookings cannot exceed total_bookings.")
        if (
            self.new_tenants_current_period + self.new_tenants_previous_period
            > self.total_owners
        ):
            raise ValueError(
                "Sum of new_tenants_current_period and new_tenants_previous_period cannot exceed total_owners."
            )
        if (
            self.new_facilities_current_period + self.new_facilities_previous_period
            > self.total_facilities
        ):
            raise ValueError(
                "Sum of new_facilities_current_period and new_facilities_previous_period cannot exceed total_facilities."
            )
        if (
            self.tenant_growth_delta
            != self.new_tenants_current_period - self.new_tenants_previous_period
        ):
            raise ValueError(
                "tenant_growth_delta must equal new_tenants_current_period - new_tenants_previous_period."
            )
        if self.new_tenants_previous_period == 0 and self.tenant_growth_pct is not None:
            raise ValueError(
                "tenant_growth_pct must be None when new_tenants_previous_period is 0."
            )

        window_dates = (
            self.period_start_date,
            self.period_end_date,
            self.previous_period_start_date,
            self.previous_period_end_date,
        )
        if any(d is not None for d in window_dates):
            if not all(d is not None for d in window_dates):
                raise ValueError(
                    "All four platform comparison window dates must either be set together or all be None."
                )
            assert (
                self.period_start_date is not None
                and self.period_end_date is not None
                and self.previous_period_start_date is not None
                and self.previous_period_end_date is not None
            )
            if (self.period_end_date - self.period_start_date).days + 1 != self.period_days:
                raise ValueError(
                    "period_start_date and period_end_date span must equal period_days."
                )
            if (
                self.previous_period_end_date - self.previous_period_start_date
            ).days + 1 != self.period_days:
                raise ValueError(
                    "previous_period_start_date and previous_period_end_date span must equal period_days."
                )
            if self.previous_period_end_date != self.period_start_date - _dt.timedelta(days=1):
                raise ValueError(
                    "previous_period_end_date must immediately precede period_start_date."
                )

        return self
