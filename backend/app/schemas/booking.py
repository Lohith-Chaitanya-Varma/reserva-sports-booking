"""
Pydantic v2 Schemas for Bookings and Slot Holds adhering to RESERVA v2.11.
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class BookingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_id: uuid.UUID
    start_time: datetime
    end_time: datetime
    idempotency_key: str = Field(min_length=1, max_length=255)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_and_normalize_timestamps(self) -> "BookingCreateRequest":
        # 1. Strictly reject naive datetimes (prevent silent server-local interpretation)
        if self.start_time.tzinfo is None or self.start_time.tzinfo.utcoffset(self.start_time) is None:
            raise ValueError("start_time must be a timezone-aware ISO 8601 datetime.")
        if self.end_time.tzinfo is None or self.end_time.tzinfo.utcoffset(self.end_time) is None:
            raise ValueError("end_time must be a timezone-aware ISO 8601 datetime.")

        # 2. Normalize to UTC
        start_utc = self.start_time.astimezone(timezone.utc)
        end_utc = self.end_time.astimezone(timezone.utc)

        # 3. Reject start_time >= end_time
        if start_utc >= end_utc:
            raise ValueError("start_time must be strictly before end_time.")

        self.start_time = start_utc
        self.end_time = end_utc
        return self


class BookingCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cancellation_reason: Optional[str] = Field(default=None, max_length=500)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    resource_id: uuid.UUID
    start_time: str
    end_time: str
    status: str
    total_price: Decimal
    idempotency_key: str
    notes: Optional[str]
    expires_at: Optional[datetime]
    created_at: datetime
    confirmed_at: Optional[datetime]
    cancelled_at: Optional[datetime]
    cancellation_reason: Optional[str]

    @classmethod
    def from_orm_booking(cls, booking) -> "BookingResponse":
        """Construct response model handling PostgreSQL Range[datetime] serialization."""
        start_iso = booking.time_range.lower.strftime("%Y-%m-%dT%H:%M:%SZ")
        end_iso = booking.time_range.upper.strftime("%Y-%m-%dT%H:%M:%SZ")
        return cls(
            id=booking.id,
            customer_id=booking.customer_id,
            resource_id=booking.resource_id,
            start_time=start_iso,
            end_time=end_iso,
            status=booking.status.value if hasattr(booking.status, "value") else str(booking.status),
            total_price=booking.total_price,
            idempotency_key=booking.idempotency_key,
            notes=booking.notes,
            expires_at=booking.expires_at,
            created_at=booking.created_at,
            confirmed_at=booking.confirmed_at,
            cancelled_at=booking.cancelled_at,
            cancellation_reason=booking.cancellation_reason,
        )

