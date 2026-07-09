"""add knowledge base tables

Revision ID: 472a5fb5f0b9
Revises: 8ca3e17ea6f4
Create Date: 2026-07-04 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '472a5fb5f0b9'
down_revision: Union[str, Sequence[str], None] = '8ca3e17ea6f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_KB_TABLES = ["kb_collections", "kb_documents", "kb_chunks"]


def upgrade() -> None:
    # Phase 3.3 (document/Phases/phase-3.3-knowledge-base.md): tenant document
    # collections -> parsed/chunked text -> Postgres full-text search. See
    # this session's status note in that doc for why retrieval is FTS
    # (tsvector/ts_rank), not pgvector/neural embeddings as originally
    # planned — no GPU/model-download infra available this session.
    op.create_table(
        'kb_collections',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_kb_collections_tenant_id', 'kb_collections', ['tenant_id'])

    op.create_table(
        'kb_documents',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('collection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('title', sa.String(), nullable=False),
        sa.Column('mime', sa.String(), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False, server_default='processing'),
        sa.Column('error', sa.String(), nullable=True),
        sa.Column('chunk_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['collection_id'], ['kb_collections.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_kb_documents_tenant_id', 'kb_documents', ['tenant_id'])
    op.create_index('ix_kb_documents_collection_id', 'kb_documents', ['collection_id'])

    op.create_table(
        'kb_chunks',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('text', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id']),
        sa.ForeignKeyConstraint(['document_id'], ['kb_documents.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_kb_chunks_tenant_id', 'kb_chunks', ['tenant_id'])
    op.create_index('ix_kb_chunks_document_id', 'kb_chunks', ['document_id'])

    # Stored generated column, not a SQLAlchemy-managed field — Postgres
    # (co)maintains it from `text` on every insert/update, so the ORM never
    # writes to it directly (any INSERT that named this column would error,
    # "cannot insert into a generated column"; the model simply never sets it).
    op.execute(
        "ALTER TABLE kb_chunks ADD COLUMN tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', text)) STORED"
    )
    op.execute("CREATE INDEX ix_kb_chunks_tsv ON kb_chunks USING GIN (tsv)")

    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(_KB_TABLES)} TO app_user, service_user"
    )
    for table in _KB_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = current_setting('app.tenant_id')::uuid)"
        )


def downgrade() -> None:
    for table in _KB_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.execute(f"REVOKE ALL ON {', '.join(_KB_TABLES)} FROM app_user, service_user")
    op.drop_table('kb_chunks')
    op.drop_table('kb_documents')
    op.drop_table('kb_collections')
