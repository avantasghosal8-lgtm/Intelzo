"""add tenant recording_retention_days

Revision ID: 0b58fce0f4e4
Revises: 21a9f14724b9
Create Date: 2026-07-04 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0b58fce0f4e4'
down_revision: Union[str, Sequence[str], None] = '21a9f14724b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    # §4): per-tenant configurable recording retention, consumed by
    # app/retention.py's daily purge job.
    op.add_column("tenants", sa.Column("recording_retention_days", sa.Integer(), nullable=False, server_default="90"))


def downgrade() -> None:
    op.drop_column("tenants", "recording_retention_days")
