"""Phase 7A: opportunity candidates tables.

Revision ID: 015_opportunity_candidates
Revises: 014_channel_market_cohorts
Create Date: 2026-09-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "015_opportunity_candidates"
down_revision = "014_channel_market_cohorts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "opportunity_candidates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("canonical_key", sa.String(64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("primary_source_kind", sa.String(32), nullable=False),
        sa.Column("primary_source_ref", sa.String(256), nullable=False),
        sa.Column("gap_kinds", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("angle_text", sa.Text(), nullable=True),
        sa.Column("demand_score", sa.Float(), nullable=True),
        sa.Column("performance_score", sa.Float(), nullable=True),
        sa.Column("supply_score", sa.Float(), nullable=True),
        sa.Column("saturation_risk", sa.Float(), nullable=True),
        sa.Column("momentum_score", sa.Float(), nullable=True),
        sa.Column("audience_gap_score", sa.Float(), nullable=True),
        sa.Column("emerging_signal_score", sa.Float(), nullable=True),
        sa.Column("opportunity_score", sa.Float(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("weight_profile", sa.String(32), nullable=False, server_default="balanced"),
        sa.Column("generality", sa.String(32), nullable=True),
        sa.Column("channel_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence_n", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("negatives", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("components_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("taxonomy_version", sa.String(64), nullable=False),
        sa.Column("scoring_version", sa.String(64), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "canonical_key", name="uq_opportunity_candidates_ws_key"),
    )
    op.create_index("ix_opportunity_candidates_workspace_id", "opportunity_candidates", ["workspace_id"])
    op.create_index(
        "ix_opportunity_candidates_score", "opportunity_candidates", ["workspace_id", "opportunity_score"]
    )

    op.create_table(
        "opportunity_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("opportunity_id", sa.String(36), sa.ForeignKey("opportunity_candidates.id"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("ref_id", sa.String(256), nullable=True),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("meta", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_opportunity_evidence_opportunity_id", "opportunity_evidence", ["opportunity_id"])

    op.create_table(
        "opportunity_score_history",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("opportunity_id", sa.String(36), sa.ForeignKey("opportunity_candidates.id"), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scoring_version", sa.String(64), nullable=False),
        sa.Column("weight_profile", sa.String(32), nullable=False),
        sa.Column("scores", postgresql.JSONB(), nullable=False),
    )
    op.create_index(
        "ix_opportunity_score_history_opp_calc",
        "opportunity_score_history",
        ["opportunity_id", "calculated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_opportunity_score_history_opp_calc", table_name="opportunity_score_history")
    op.drop_table("opportunity_score_history")
    op.drop_index("ix_opportunity_evidence_opportunity_id", table_name="opportunity_evidence")
    op.drop_table("opportunity_evidence")
    op.drop_index("ix_opportunity_candidates_score", table_name="opportunity_candidates")
    op.drop_index("ix_opportunity_candidates_workspace_id", table_name="opportunity_candidates")
    op.drop_table("opportunity_candidates")
