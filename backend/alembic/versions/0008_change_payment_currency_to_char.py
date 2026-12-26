"""change payments.currency column from VARCHAR(3) to CHAR(3)

Revision ID: 0008_change_payment_currency_to_char
Revises: 0007_expand_payment_status_enum
Create Date: 2026-11-15
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0008_change_payment_currency_to_char"
down_revision: Union[str, None] = "0007_expand_payment_status_enum"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Widen alembic_version.version_num to allow revision IDs > 32 characters
    op.execute("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)")

    # 2. Alter payments.currency from VARCHAR(3) to CHAR(3), preserving default and nullability
    op.alter_column(
        "payments",
        "currency",
        type_=sa.CHAR(length=3),
        existing_type=sa.String(length=3),
        existing_nullable=False,
        existing_server_default="USD",
    )


def downgrade() -> None:
    # Reverse payments.currency from CHAR(3) back to VARCHAR(3)
    op.alter_column(
        "payments",
        "currency",
        type_=sa.String(length=3),
        existing_type=sa.CHAR(length=3),
        existing_nullable=False,
        existing_server_default="USD",
    )
