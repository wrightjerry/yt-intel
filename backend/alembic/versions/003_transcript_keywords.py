"""Phase 2: store Apify tags/categories on transcripts.

Revision ID: 003_transcript_keywords
Revises: 002_phase2
Create Date: 2026-09-01
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "003_transcript_keywords"
down_revision = "002_phase2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("transcripts", sa.Column("keywords", postgresql.JSONB(), nullable=True))
    op.add_column("transcripts", sa.Column("categories", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("transcripts", "categories")
    op.drop_column("transcripts", "keywords")
