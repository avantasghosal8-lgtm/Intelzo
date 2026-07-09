"""add did_pool

Revision ID: a2f1470ac060
Revises: 17059174a48f
Create Date: 2026-07-04 17:10:48.326362

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a2f1470ac060'
down_revision: Union[str, Sequence[str], None] = '17059174a48f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 4 (document/Phases/phase-4-telephony-and-sip.md §3): platform-
    # owned DID inventory. No tenant_id column — same "global, not
    # tenant-owned" shape as `plans` (b95a305d3ca1) — so no RLS policy here,
    # only the same grant every non-owner DB role needs to read/write it.
    op.create_table(
        'did_pool',
        sa.Column('number', sa.String(), nullable=False),
        sa.Column('provider', sa.String(), nullable=False, server_default='plivo'),
        sa.Column('monthly_cost_inr', sa.Numeric(), nullable=True),
        sa.Column('status', sa.String(), nullable=False, server_default='available'),
        sa.Column('assigned_tenant_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('assigned_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cooling_off_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['assigned_tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('number'),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON did_pool TO app_user, service_user")


def downgrade() -> None:
    op.execute("REVOKE ALL ON did_pool FROM app_user, service_user")
    op.drop_table('did_pool')
