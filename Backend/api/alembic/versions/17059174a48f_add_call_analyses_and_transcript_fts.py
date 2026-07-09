"""add call_analyses and transcript full-text search

Revision ID: 17059174a48f
Revises: e929ccd3642e
Create Date: 2026-07-04 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '17059174a48f'
down_revision: Union[str, Sequence[str], None] = 'e929ccd3642e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 3.5 (document/Phases/phase-3.5-call-intelligence.md): one
    # analysis per call — summary/sentiment/goal_achieved judged against the
    # call's flow success_criteria when it has one, plus free-form tags.
    op.create_table(
        'call_analyses',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('call_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('summary', sa.String(), nullable=False),
        sa.Column('sentiment', sa.String(), nullable=False),  # positive|neutral|negative
        sa.Column('goal_achieved', sa.Boolean(), nullable=True),
        sa.Column('goal_reason', sa.String(), nullable=True),
        sa.Column('tags', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'),
        sa.Column('model', sa.String(), nullable=False),
        sa.Column('prompt_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['call_id'], ['calls.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('call_id', name='uq_call_analyses_call_id'),
    )
    op.create_index('ix_call_analyses_tenant_id', 'call_analyses', ['tenant_id'])

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON call_analyses TO app_user, service_user")
    op.execute("ALTER TABLE call_analyses ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE call_analyses FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON call_analyses "
        "USING (tenant_id = current_setting('app.tenant_id')::uuid)"
    )

    # Transcript full-text search — same generated-column + GIN pattern as
    # kb_chunks.tsv (Phase 3.3).
    op.execute(
        "ALTER TABLE transcripts ADD COLUMN tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', text)) STORED"
    )
    op.execute("CREATE INDEX ix_transcripts_tsv ON transcripts USING GIN (tsv)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_transcripts_tsv")
    op.execute("ALTER TABLE transcripts DROP COLUMN IF EXISTS tsv")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON call_analyses")
    op.execute("REVOKE ALL ON call_analyses FROM app_user, service_user")
    op.drop_table('call_analyses')
