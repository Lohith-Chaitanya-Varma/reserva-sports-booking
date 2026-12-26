"""expand idx_bookings_expires_at partial index to include pending_payment

Revision ID: 0009_expand_idx_bookings_expires_at
Revises: 0008_change_payment_currency_to_char
Create Date: 2026-12-02
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0009_expand_idx_bookings_expires_at"
down_revision: Union[str, None] = "0008_change_payment_currency_to_char"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Recreate idx_bookings_expires_at to cover both pending_hold and pending_payment."""
    op.drop_index("idx_bookings_expires_at", table_name="bookings", if_exists=True)
    op.create_index(
        "idx_bookings_expires_at",
        "bookings",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('pending_hold', 'pending_payment')"),
    )


def downgrade() -> None:
    """Restore original idx_bookings_expires_at predicate covering pending_hold only."""
    op.drop_index("idx_bookings_expires_at", table_name="bookings", if_exists=True)
    op.create_index(
        "idx_bookings_expires_at",
        "bookings",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending_hold'"),
    )
