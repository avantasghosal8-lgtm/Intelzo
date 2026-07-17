"""add tenant holidays

Revision ID: b7c9d1e3f5a7
Revises: a1b2c3d4e5f6
Create Date: 2026-07-17 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b7c9d1e3f5a7'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Tenant-configurable holidays the AI must not book into:
    # {"weekly": ["sun", ...], "dates": ["2026-08-15", ...]}. Injected as a
    # plain-language persona notice at runtime-config resolve time, not a
    # RuntimeConfig field — see models.Tenant.holidays docstring.
    op.add_column(
        "tenants",
        sa.Column("holidays", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )


def downgrade() -> None:
    op.drop_column("tenants", "holidays")
