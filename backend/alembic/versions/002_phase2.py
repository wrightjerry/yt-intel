"""Phase 2 transcript tables and content_format.

Revision ID: 002_phase2
Revises: 001_phase1
Create Date: 2026-09-01
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "002_phase2"
down_revision = "001_phase1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "videos",
        sa.Column("content_format", sa.String(32), nullable=False, server_default="unknown"),
    )
    op.execute(
        """
        UPDATE videos SET content_format = CASE
            WHEN live_broadcast_content = 'live' THEN 'live'
            WHEN live_broadcast_content = 'upcoming' THEN 'premiere'
            WHEN is_short IS TRUE OR COALESCE(duration_seconds, 999) <= 60 THEN 'short'
            WHEN duration_seconds IS NULL THEN 'unknown'
            ELSE 'long_form'
        END
        """
    )

    op.create_table(
        "transcripts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False, server_default="apify"),
        sa.Column("provider_actor_id", sa.String(128), nullable=True),
        sa.Column("language", sa.String(16), nullable=True),
        sa.Column("transcript_type", sa.String(32), nullable=True),
        sa.Column("is_auto_generated", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("full_text", sa.Text(), nullable=True),
        sa.Column("word_count", sa.Integer(), nullable=True),
        sa.Column("segment_count", sa.Integer(), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("quality_status", sa.String(32), nullable=True),
        sa.Column("coverage_ratio", sa.Float(), nullable=True),
        sa.Column("quality_details", postgresql.JSONB(), nullable=True),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=True),
        sa.Column("parser_version", sa.String(32), nullable=True),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("video_id", name="uq_transcripts_video_id"),
    )
    op.create_index("ix_transcripts_video_id", "transcripts", ["video_id"])
    op.create_index("ix_transcripts_quality_status", "transcripts", ["quality_status"])
    op.create_index("ix_transcripts_status", "transcripts", ["status"])

    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("transcript_id", sa.String(36), sa.ForeignKey("transcripts.id"), nullable=False),
        sa.Column("segment_index", sa.Integer(), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.UniqueConstraint("transcript_id", "segment_index", name="uq_transcript_segment_index"),
    )
    op.create_index("ix_transcript_segments_transcript_id", "transcript_segments", ["transcript_id"])

    op.create_table(
        "provider_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.String(128), nullable=True),
        sa.Column("videos_requested", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("videos_successful", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("videos_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("runtime_seconds", sa.Float(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider_run_id", sa.String(64), nullable=True),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("extra", postgresql.JSONB(), nullable=True),
    )
    op.create_index("ix_provider_runs_job_id", "provider_runs", ["ingestion_job_id"])


def downgrade() -> None:
    op.drop_table("provider_runs")
    op.drop_table("transcript_segments")
    op.drop_table("transcripts")
    op.drop_column("videos", "content_format")
