"""add api_keys.key_preview

Revision ID: 9a1e6f2b4d7c
Revises: 27c34f1d23ec
Create Date: 2026-07-03 20:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '9a1e6f2b4d7c'
down_revision: Union[str, Sequence[str], None] = '27c34f1d23ec'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 3 /settings API-keys tab needs a human-recognizable preview
    # (last 4 chars of the plaintext key). Can only be captured at creation
    # time — key_hash's tail is unrelated to the plaintext and useless as a
    # preview. Additive, backfilled empty for any pre-existing rows (there
    # are none yet — this table has no writers before this phase).
    op.add_column('api_keys', sa.Column('key_preview', sa.String(), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('api_keys', 'key_preview')
