"""expand payment status enum with disputed, refund_required, and refunded

Revision ID: 0007_expand_payment_status_enum
Revises: 0006_create_payments
Create Date: 2026-11-15
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0007_expand_payment_status_enum"
down_revision: Union[str, None] = "0006_create_payments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # In PostgreSQL, ALTER TYPE ... ADD VALUE cannot run inside a multi-statement transaction block.
    # op.get_context().autocommit_block() enables autocommit mode for these non-transactional statements.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'disputed'")
        op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'refund_required'")
        op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'refunded'")


def downgrade() -> None:
    # PostgreSQL does not natively support removing values from an ENUM type without dropping and recreating the type,
    # which would require dropping constraints, rewriting dependent columns, and risking financial data loss.
    # Consequently, this enum expansion is irreversible by design to protect ledger integrity.
    raise NotImplementedError(
        "Downgrading 'payment_status' enum values ('disputed', 'refund_required', 'refunded') is not supported "
        "in PostgreSQL without risking financial data loss."
    )
