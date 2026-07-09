"""add tenant embed_allowed_origins

Revision ID: 27c34f1d23ec
Revises: b95a305d3ca1
Create Date: 2026-07-03 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '27c34f1d23ec'
down_revision: Union[str, Sequence[str], None] = 'b95a305d3ca1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 3 (document/Phases/phase-3-portal-and-embed.md §4): the embed
    # widget's POST /embed-tokens validates the caller's Origin against this
    # per-tenant allowlist before minting a LiveKit token. Additive-only,
    # no backfill needed — default '[]' means "no origins allowed yet",
    # matching the safe-by-default posture of the rest of this schema.
    op.add_column(
        'tenants',
        sa.Column(
            'embed_allowed_origins',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default='[]',
        ),
    )


def downgrade() -> None:
    op.drop_column('tenants', 'embed_allowed_origins')
