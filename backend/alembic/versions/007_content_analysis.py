"""Phase 4A: content analysis runs + chunk cache.

Revision ID: 007_content_analysis
Revises: 006_comment_demand
Create Date: 2026-09-05
"""

from alembic import op
import sqlalchemy as sa

revision = "007_content_analysis"
down_revision = "006_comment_demand"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_analysis_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("transcript_id", sa.String(36), sa.ForeignKey("transcripts.id"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("analysis_version", sa.String(32), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False, server_default=""),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("video_id", "analysis_version", name="uq_content_analysis_runs_video_version"),
    )
    op.create_index("ix_content_analysis_runs_channel_id", "content_analysis_runs", ["channel_id"])
    op.create_index("ix_content_analysis_runs_status", "content_analysis_runs", ["status"])

    op.create_table(
        "content_analysis_chunks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("content_analysis_runs.id"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("text_hash", sa.String(64), nullable=False),
        sa.Column("token_estimate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.UniqueConstraint("run_id", "chunk_index", name="uq_content_analysis_chunks_run_index"),
    )
    op.create_index("ix_content_analysis_chunks_run_id", "content_analysis_chunks", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_content_analysis_chunks_run_id", table_name="content_analysis_chunks")
    op.drop_table("content_analysis_chunks")
    op.drop_index("ix_content_analysis_runs_status", table_name="content_analysis_runs")
    op.drop_index("ix_content_analysis_runs_channel_id", table_name="content_analysis_runs")
    op.drop_table("content_analysis_runs")
