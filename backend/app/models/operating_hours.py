"""
OperatingHours ORM Model adhering to RESERVA v2.11 Section 7.4.
"""
import uuid
from datetime import datetime, time
from typing import TYPE_CHECKING, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    SmallInteger,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.facility import Facility


class OperatingHours(Base):
    __tablename__ = "operating_hours"

    __table_args__ = (
        CheckConstraint(
            "day_of_week >= 0 AND day_of_week <= 6",
            name="chk_operating_hours_day",
        ),
        CheckConstraint(
            "(is_closed = TRUE AND is_24_hours = FALSE AND open_time IS NULL AND close_time IS NULL) "
            "OR (is_closed = FALSE AND is_24_hours = TRUE AND open_time IS NULL AND close_time IS NULL) "
            "OR (is_closed = FALSE AND is_24_hours = FALSE AND open_time IS NOT NULL AND close_time IS NOT NULL AND open_time != close_time)",
            name="chk_operating_hours_mode",
        ),
        UniqueConstraint("facility_id", "day_of_week", name="idx_operating_hours_facility_day"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    facility_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("facilities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    day_of_week: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )
    is_closed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    is_24_hours: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    open_time: Mapped[Optional[time]] = mapped_column(
        Time,
        nullable=True,
    )
    close_time: Mapped[Optional[time]] = mapped_column(
        Time,
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relational mappings
    facility: Mapped["Facility"] = relationship("Facility", back_populates="operating_hours")

