"""
Booking ORM Model adhering to RESERVA v2.11 Section 7.7.
"""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional
import sqlalchemy as sa
from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import Range, TSTZRANGE, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.models.enums import BookingStatus

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.resource import Resource
    from app.models.idempotency import IdempotencyRegistry
    from app.models.payment import Payment


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("idx_bookings_customer_id", "customer_id"),
        Index("idx_bookings_resource_id", "resource_id"),
        Index("idx_bookings_status", "status"),
        Index(
            "idx_bookings_expires_at",
            "expires_at",
            postgresql_where=sa.text("status IN ('pending_hold', 'pending_payment')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    time_range: Mapped[Range[datetime]] = mapped_column(
        TSTZRANGE,
        nullable=False,
    )
    status: Mapped[BookingStatus] = mapped_column(
        SAEnum(
            BookingStatus,
            name="booking_status",
            native_enum=True,
            values_callable=lambda x: [e.value for e in x],
        ),
        default=BookingStatus.PENDING_HOLD,
        nullable=False,
    )
    total_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    customer: Mapped["User"] = relationship("User", passive_deletes=True)
    resource: Mapped["Resource"] = relationship("Resource", passive_deletes=True)
    idempotency_entry: Mapped[Optional["IdempotencyRegistry"]] = relationship(
        "IdempotencyRegistry",
        back_populates="booking",
        uselist=False,
        foreign_keys="IdempotencyRegistry.booking_id",
    )
    payment: Mapped[Optional["Payment"]] = relationship(
        "Payment",
        back_populates="booking",
        uselist=False,
        foreign_keys="Payment.booking_id",
        passive_deletes=True,
    )

