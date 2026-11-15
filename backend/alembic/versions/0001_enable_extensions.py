"""enable btree_gist and pgcrypto extensions

Revision ID: 0001_enable_extensions
Revises: 
Create Date: 2026-11-10
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0001_enable_extensions'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Enable PostgreSQL extensions required for GiST exclusion constraints and pgcrypto."""
    with op.get_context().autocommit_block():
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")
        op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")


def downgrade() -> None:
    """Drop PostgreSQL extensions on downgrade."""
    with op.get_context().autocommit_block():
        op.execute("DROP EXTENSION IF EXISTS pgcrypto;")
        op.execute("DROP EXTENSION IF EXISTS btree_gist;")

