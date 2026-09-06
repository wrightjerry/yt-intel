"""Phase 1 factual data engine tables.

Revision ID: 001_phase1
Revises:
Create Date: 2026-08-31
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "001_phase1"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("channel_id", sa.String(36), nullable=True),
        sa.Column("input_ref", sa.Text(), nullable=True),
        sa.Column("provider", sa.String(32), nullable=False, server_default="youtube"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("item_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_ingestion_jobs_status", "ingestion_jobs", ["status"])

    op.create_table(
        "channels",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("youtube_channel_id", sa.String(32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("custom_url", sa.String(255), nullable=True),
        sa.Column("country", sa.String(8), nullable=True),
        sa.Column("thumbnail_url", sa.Text(), nullable=True),
        sa.Column("uploads_playlist_id", sa.String(64), nullable=True),
        sa.Column("subscriber_count", sa.BigInteger(), nullable=True),
        sa.Column("hidden_subscriber_count", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("video_count", sa.Integer(), nullable=True),
        sa.Column("view_count", sa.BigInteger(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stats_collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("youtube_channel_id"),
    )
    op.create_index("ix_channels_youtube_channel_id", "channels", ["youtube_channel_id"], unique=True)

    op.create_foreign_key(
        "fk_ingestion_jobs_channel",
        "ingestion_jobs",
        "channels",
        ["channel_id"],
        ["id"],
    )

    op.create_table(
        "channel_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("subscriber_count", sa.BigInteger(), nullable=True),
        sa.Column("view_count", sa.BigInteger(), nullable=True),
        sa.Column("video_count", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(32), nullable=False, server_default="youtube"),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.UniqueConstraint("channel_id", "observed_at", "ingestion_job_id", name="uq_channel_snap_job"),
    )
    op.create_index("ix_channel_snapshots_channel_id", "channel_snapshots", ["channel_id"])
    op.create_index("ix_channel_snapshots_observed_at", "channel_snapshots", ["observed_at"])

    op.create_table(
        "videos",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("youtube_video_id", sa.String(16), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("thumbnail_url", sa.Text(), nullable=True),
        sa.Column("duration_iso", sa.String(32), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("is_short", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("category_id", sa.String(16), nullable=True),
        sa.Column("tags", postgresql.JSONB(), nullable=True),
        sa.Column("default_language", sa.String(16), nullable=True),
        sa.Column("default_audio_language", sa.String(16), nullable=True),
        sa.Column("live_broadcast_content", sa.String(32), nullable=True),
        sa.Column("privacy_status", sa.String(32), nullable=True),
        sa.Column("embeddable", sa.Boolean(), nullable=True),
        sa.Column("topic_categories", postgresql.JSONB(), nullable=True),
        sa.Column("view_count", sa.BigInteger(), nullable=True),
        sa.Column("like_count", sa.BigInteger(), nullable=True),
        sa.Column("comment_count", sa.BigInteger(), nullable=True),
        sa.Column("stats_collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("age_in_days", sa.Integer(), nullable=True),
        sa.Column("views_per_day", sa.Float(), nullable=True),
        sa.Column("likes_per_1000_views", sa.Float(), nullable=True),
        sa.Column("comments_per_1000_views", sa.Float(), nullable=True),
        sa.Column("engagement_proxy", sa.Float(), nullable=True),
        sa.Column("title_length", sa.Integer(), nullable=True),
        sa.Column("title_word_count", sa.Integer(), nullable=True),
        sa.Column("title_contains_number", sa.Boolean(), nullable=True),
        sa.Column("title_contains_currency", sa.Boolean(), nullable=True),
        sa.Column("title_contains_question", sa.Boolean(), nullable=True),
        sa.Column("title_contains_negative_language", sa.Boolean(), nullable=True),
        sa.Column("title_contains_positive_language", sa.Boolean(), nullable=True),
        sa.Column("availability", sa.String(32), nullable=False, server_default="public"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("youtube_video_id", name="uq_videos_youtube_id"),
    )
    op.create_index("ix_videos_channel_id", "videos", ["channel_id"])
    op.create_index("ix_videos_published_at", "videos", ["published_at"])

    op.create_table(
        "video_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("view_count", sa.BigInteger(), nullable=True),
        sa.Column("like_count", sa.BigInteger(), nullable=True),
        sa.Column("comment_count", sa.BigInteger(), nullable=True),
        sa.Column("channel_subscriber_count_at_observation", sa.BigInteger(), nullable=True),
        sa.Column("source", sa.String(32), nullable=False, server_default="youtube"),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.UniqueConstraint("video_id", "observed_at", "ingestion_job_id", name="uq_video_snap_job"),
    )
    op.create_index("ix_video_snapshots_video_id", "video_snapshots", ["video_id"])
    op.create_index("ix_video_snapshots_observed_at", "video_snapshots", ["observed_at"])

    op.create_table(
        "channel_baselines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("reference_group", sa.String(32), nullable=False),
        sa.Column("video_count", sa.Integer(), nullable=False),
        sa.Column("median_views", sa.Float(), nullable=True),
        sa.Column("mean_views", sa.Float(), nullable=True),
        sa.Column("stddev_views", sa.Float(), nullable=True),
        sa.Column("mad_views", sa.Float(), nullable=True),
        sa.Column("calculation_version", sa.String(32), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("channel_id", "reference_group", "calculation_version", name="uq_channel_baseline"),
    )
    op.create_index("ix_channel_baselines_channel_id", "channel_baselines", ["channel_id"])

    op.create_table(
        "video_performance_metrics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("reference_group", sa.String(32), nullable=False),
        sa.Column("relative_performance", sa.Float(), nullable=True),
        sa.Column("percentile_rank", sa.Float(), nullable=True),
        sa.Column("z_score", sa.Float(), nullable=True),
        sa.Column("robust_z_score", sa.Float(), nullable=True),
        sa.Column("performance_bucket", sa.String(32), nullable=True),
        sa.Column("age_bucket", sa.String(16), nullable=True),
        sa.Column("age_bucket_relative_performance", sa.Float(), nullable=True),
        sa.Column("subscriber_ratio", sa.Float(), nullable=True),
        sa.Column("calculation_version", sa.String(32), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("video_id", "reference_group", "calculation_version", name="uq_video_perf"),
    )
    op.create_index("ix_video_performance_metrics_video_id", "video_performance_metrics", ["video_id"])

    op.create_table(
        "api_raw_responses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("item_id", sa.String(64), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processing_version", sa.String(32), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
    )
    op.create_index("ix_api_raw_responses_job_id", "api_raw_responses", ["ingestion_job_id"])

    op.create_table(
        "api_usage",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("quota_units", sa.Integer(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_api_usage_occurred_at", "api_usage", ["occurred_at"])


def downgrade() -> None:
    op.drop_table("api_usage")
    op.drop_table("api_raw_responses")
    op.drop_table("video_performance_metrics")
    op.drop_table("channel_baselines")
    op.drop_table("video_snapshots")
    op.drop_table("videos")
    op.drop_table("channel_snapshots")
    op.drop_constraint("fk_ingestion_jobs_channel", "ingestion_jobs", type_="foreignkey")
    op.drop_table("channels")
    op.drop_table("ingestion_jobs")
