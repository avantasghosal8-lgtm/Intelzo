"""add forms, call_flows.extraction_form_id, call_captures.form_id/source

Revision ID: a1b2c3d4e5f6
Revises: f3a8c1d2e4b6
Create Date: 2026-07-06 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, Sequence[str], None] = 'f3a8c1d2e4b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ["forms"]


def upgrade() -> None:
    # Phase 8 (document/Phases/phase-8-integration-studio-and-forms.md §5a):
    # a standalone, reusable field-list entity a tenant builds once and
    # attaches to flows — deliberately NOT threaded through RuntimeConfig/
    # the engine (see the phase doc's status note): attaching a form to a
    # flow copies its `fields` into the flow's own `variables` at attach
    # time, so the agent only ever needs to understand `FlowVariable`,
    # never a second "form" concept.
    op.create_table(
        'forms',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('description', sa.String(), nullable=False, server_default=''),
        sa.Column('fields', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_forms_tenant_id', 'forms', ['tenant_id'])

    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(_TABLES)} TO app_user, service_user")
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = current_setting('app.tenant_id')::uuid)"
        )

    # §6: a prompt-type flow may name a form as its post-call structured-
    # extraction schema — nullable, so every existing flow is unaffected.
    op.add_column('call_flows', sa.Column('extraction_form_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        'fk_call_flows_extraction_form_id', 'call_flows', 'forms', ['extraction_form_id'], ['id']
    )

    # §7: which form (if any) a capture's fields trace back to, and
    # whether it was captured live in-call (Phase 7's existing mechanism)
    # or extracted post-call from the transcript (Phase 8 §6). Existing
    # rows backfill to source='in_call' (every row written before this
    # migration came from the in-call path) and form_id=NULL (no
    # traceable form — see the phase doc's status note on why in-call
    # captures aren't tagged to a specific form this pass).
    op.add_column('call_captures', sa.Column('form_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column(
        'call_captures', sa.Column('source', sa.String(), nullable=False, server_default='in_call')
    )
    op.create_foreign_key('fk_call_captures_form_id', 'call_captures', 'forms', ['form_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('fk_call_captures_form_id', 'call_captures', type_='foreignkey')
    op.drop_column('call_captures', 'source')
    op.drop_column('call_captures', 'form_id')

    op.drop_constraint('fk_call_flows_extraction_form_id', 'call_flows', type_='foreignkey')
    op.drop_column('call_flows', 'extraction_form_id')

    for table in _TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.execute(f"REVOKE ALL ON {', '.join(_TABLES)} FROM app_user, service_user")
    op.drop_table('forms')
