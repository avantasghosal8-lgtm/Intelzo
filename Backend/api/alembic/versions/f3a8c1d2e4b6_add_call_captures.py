"""add call_captures

Revision ID: f3a8c1d2e4b6
Revises: 0b58fce0f4e4
Create Date: 2026-07-05 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'f3a8c1d2e4b6'
down_revision: Union[str, Sequence[str], None] = '0b58fce0f4e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ["call_captures"]


def upgrade() -> None:
    # Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
    # §6c/§8): the "voice-filled intake form" submission — one row per call.
    # call_flow_id pins the exact published flow *version* the values were
    # captured against (load-bearing — see the model's docstring), so it's
    # a real FK, not just an informational column.
    op.create_table(
        'call_captures',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('call_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('call_flow_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['call_id'], ['calls.id']),
        sa.ForeignKeyConstraint(['call_flow_id'], ['call_flows.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('call_id', name='uq_call_captures_call_id'),
    )
    op.create_index('ix_call_captures_tenant_id', 'call_captures', ['tenant_id'])

    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(_TABLES)} TO app_user, service_user")
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = current_setting('app.tenant_id')::uuid)"
        )


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.execute(f"REVOKE ALL ON {', '.join(_TABLES)} FROM app_user, service_user")
    op.drop_table('call_captures')
