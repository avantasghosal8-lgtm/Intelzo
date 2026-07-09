"""add call_flows.flow_group_id

Revision ID: 8ca3e17ea6f4
Revises: 9a1e6f2b4d7c
Create Date: 2026-07-04 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '8ca3e17ea6f4'
down_revision: Union[str, Sequence[str], None] = '9a1e6f2b4d7c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 3.2 (document/Phases/phase-3.2-flow-studio.md §5): a version
    # *lineage* id, distinct from the row's own `id` — "New draft" clones
    # share it, and publish/repoint only ever acts within one group, not
    # tenant-wide. Can't backfill via server_default (Postgres can't
    # reference a sibling column in ADD COLUMN's default), so this is
    # add-nullable -> backfill -> make-not-null, three steps.
    op.add_column('call_flows', sa.Column('flow_group_id', postgresql.UUID(as_uuid=True), nullable=True))

    # Backfill groups by (tenant_id, name) rather than one group per row —
    # that's the closest match to today's *implicit* lineage semantics
    # (new_draft_call_flow already picked the next version by (tenant_id,
    # name) before this migration existed), so any pre-existing multi-version
    # flow keeps being one lineage instead of splitting into unrelated rows.
    op.execute(
        """
        UPDATE call_flows AS cf
        SET flow_group_id = first_of_name.flow_group_id
        FROM (
            -- MIN() has no built-in overload for uuid; casting to text just
            -- needs *some* deterministic pick per (tenant_id, name) group,
            -- not a meaningful ordering, so lexicographic min is fine.
            SELECT tenant_id, name, MIN(id::text)::uuid AS flow_group_id
            FROM call_flows
            GROUP BY tenant_id, name
        ) AS first_of_name
        WHERE cf.tenant_id = first_of_name.tenant_id AND cf.name = first_of_name.name
        """
    )
    op.alter_column('call_flows', 'flow_group_id', nullable=False)


def downgrade() -> None:
    op.drop_column('call_flows', 'flow_group_id')
