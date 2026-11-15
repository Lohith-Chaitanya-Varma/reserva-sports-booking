"""
Idempotency Registry ORM Model adhering to RESERVA v2.11 Section 7.7b.
"""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional
from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.models.enums import IdempotencyStatus

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.booking import Booking


class IdempotencyRegistry(Base):
    __tablename__ = "idempotency_registry"
    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "idempotency_key",
            name="uq_idempotency_registry_customer_key",
        ),
        Index("idx_idempotency_registry_booking_id", "booking_id"),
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
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    booking_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=True,
    )
    status: Mapped[IdempotencyStatus] = mapped_column(
        SAEnum(
            IdempotencyStatus,
            name="idempotency_status",
            native_enum=True,
            values_callable=lambda x: [e.value for e in x],
        ),
        default=IdempotencyStatus.ACTIVE,
        nullable=False,
    )
    response_payload: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    archived_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    customer: Mapped["User"] = relationship("User", passive_deletes=True)
    booking: Mapped[Optional["Booking"]] = relationship(
        "Booking",
        back_populates="idempotency_entry",
        foreign_keys=[booking_id],
    )

