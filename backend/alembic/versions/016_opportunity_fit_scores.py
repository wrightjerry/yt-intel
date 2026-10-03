"""Phase 7B: opportunity fit / packaging score columns.

Revision ID: 016_opportunity_fit_scores
Revises: 015_opportunity_candidates
Create Date: 2026-09-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "016_opportunity_fit_scores"
down_revision = "015_opportunity_candidates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("opportunity_candidates", sa.Column("novelty_score", sa.Float(), nullable=True))
    op.add_column("opportunity_candidates", sa.Column("framework_fit", sa.Float(), nullable=True))
    op.add_column("opportunity_candidates", sa.Column("packaging_fit", sa.Float(), nullable=True))
    op.add_column("opportunity_candidates", sa.Column("evergreen_score", sa.Float(), nullable=True))
    op.add_column("opportunity_candidates", sa.Column("timeliness_score", sa.Float(), nullable=True))
    op.add_column(
        "opportunity_candidates",
        sa.Column(
            "differentiation_notes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("opportunity_candidates", "differentiation_notes")
    op.drop_column("opportunity_candidates", "timeliness_score")
    op.drop_column("opportunity_candidates", "evergreen_score")
    op.drop_column("opportunity_candidates", "packaging_fit")
    op.drop_column("opportunity_candidates", "framework_fit")
    op.drop_column("opportunity_candidates", "novelty_score")
