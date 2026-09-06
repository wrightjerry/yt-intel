"""Phase 4B: content structure summaries + sections.

Revision ID: 008_content_structure
Revises: 007_content_analysis
Create Date: 2026-09-05
"""

from alembic import op
import sqlalchemy as sa

revision = "008_content_structure"
down_revision = "007_content_analysis"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_structure_summaries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("content_analysis_runs.id"), nullable=False),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("archetype", sa.String(64), nullable=False),
        sa.Column("archetype_rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("first_stake_start", sa.Float(), nullable=True),
        sa.Column("first_stake_end", sa.Float(), nullable=True),
        sa.Column("conflict_peak_start", sa.Float(), nullable=True),
        sa.Column("conflict_peak_end", sa.Float(), nullable=True),
        sa.Column("reveal_start", sa.Float(), nullable=True),
        sa.Column("reveal_end", sa.Float(), nullable=True),
        sa.Column("raw_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("run_id", name="uq_content_structure_summaries_run"),
    )
    op.create_index("ix_content_structure_summaries_channel_id", "content_structure_summaries", ["channel_id"])
    op.create_index("ix_content_structure_summaries_video_id", "content_structure_summaries", ["video_id"])

    op.create_table(
        "content_structure_sections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("content_analysis_runs.id"), nullable=False),
        sa.Column("section_index", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("pct_duration", sa.Float(), nullable=True),
        sa.Column("function_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("devices_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("evidence_quote", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_start", sa.Float(), nullable=True),
        sa.Column("evidence_end", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint("run_id", "section_index", name="uq_content_structure_sections_run_index"),
    )
    op.create_index("ix_content_structure_sections_run_id", "content_structure_sections", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_content_structure_sections_run_id", table_name="content_structure_sections")
    op.drop_table("content_structure_sections")
    op.drop_index("ix_content_structure_summaries_video_id", table_name="content_structure_summaries")
    op.drop_index("ix_content_structure_summaries_channel_id", table_name="content_structure_summaries")
    op.drop_table("content_structure_summaries")
