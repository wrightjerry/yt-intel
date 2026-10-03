"""Phase 7C: family fields + watchlist.

Revision ID: 017_opp_families_watch
Revises: 016_opportunity_fit_scores
Create Date: 2026-09-21
"""

from alembic import op
import sqlalchemy as sa

revision = "017_opp_families_watch"
down_revision = "016_opportunity_fit_scores"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("opportunity_candidates", sa.Column("family_id", sa.String(40), nullable=True))
    op.add_column(
        "opportunity_candidates",
        sa.Column("is_family_primary", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "opportunity_candidates",
        sa.Column("family_size", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_index(
        "ix_opportunity_candidates_family",
        "opportunity_candidates",
        ["workspace_id", "family_id"],
    )

    op.create_table(
        "opportunity_watchlist",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "opportunity_id",
            sa.String(36),
            sa.ForeignKey("opportunity_candidates.id"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "opportunity_id", name="uq_opportunity_watchlist_ws_opp"),
    )
    op.create_index("ix_opportunity_watchlist_workspace_id", "opportunity_watchlist", ["workspace_id"])
    op.create_index("ix_opportunity_watchlist_opportunity_id", "opportunity_watchlist", ["opportunity_id"])


def downgrade() -> None:
    op.drop_index("ix_opportunity_watchlist_opportunity_id", table_name="opportunity_watchlist")
    op.drop_index("ix_opportunity_watchlist_workspace_id", table_name="opportunity_watchlist")
    op.drop_table("opportunity_watchlist")
    op.drop_index("ix_opportunity_candidates_family", table_name="opportunity_candidates")
    op.drop_column("opportunity_candidates", "family_size")
    op.drop_column("opportunity_candidates", "is_family_primary")
    op.drop_column("opportunity_candidates", "family_id")
