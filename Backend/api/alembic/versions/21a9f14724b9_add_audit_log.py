"""add audit_log

Revision ID: 21a9f14724b9
Revises: d4f7b2e91a3c
Create Date: 2026-07-04 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '21a9f14724b9'
down_revision: Union[str, Sequence[str], None] = 'd4f7b2e91a3c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 6 (document/Phases/phase-6-observability-security-and-scale.md
    # §4): append-only config-change audit trail. tenant_id is nullable in
    # the schema for a hypothetical tenant-less platform event, but every
    # write path this phase actually wires up populates it (even
    # platform-admin actions like plan assignment set it to the tenant the
    # action concerns).
    op.create_table(
        'audit_log',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('actor_type', sa.String(), nullable=False),  # user|platform_admin|service
        sa.Column('actor_id', sa.String(), nullable=False),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('target_type', sa.String(), nullable=False),
        sa.Column('target_id', sa.String(), nullable=False),
        sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_audit_log_tenant_id', 'audit_log', ['tenant_id'])
    op.create_index('ix_audit_log_action', 'audit_log', ['action'])

    # Append-only, enforced at the grant level, not just convention: no
    # UPDATE/DELETE for the app/service roles, only SELECT+INSERT.
    op.execute("GRANT SELECT, INSERT ON audit_log TO app_user, service_user")
    op.execute("ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_log FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON audit_log "
        "USING (tenant_id = current_setting('app.tenant_id')::uuid)"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON audit_log")
    op.execute("REVOKE ALL ON audit_log FROM app_user, service_user")
    op.drop_table('audit_log')
