"""
BlackoutDate ORM Model adhering to RESERVA v2.11 Section 7.5.
"""
import uuid
from datetime import date
from typing import TYPE_CHECKING, Optional
from sqlalchemy import (
    Date,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.facility import Facility


class BlackoutDate(Base):
    __tablename__ = "blackout_dates"

    __table_args__ = (
        UniqueConstraint("facility_id", "date", name="idx_blackout_dates_facility_date"),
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
    date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    reason: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )

    # Relational mappings
    facility: Mapped["Facility"] = relationship("Facility", back_populates="blackout_dates")

