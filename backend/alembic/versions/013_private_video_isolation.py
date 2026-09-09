"""Wipe shared tenant content and enforce private video/comment copies.

Revision ID: 013_private_video_isolation
Revises: 012_workspace_user_id_len
Create Date: 2026-09-09
"""

from alembic import op
import sqlalchemy as sa

revision = "013_private_video_isolation"
down_revision = "012_workspace_user_id_len"
branch_labels = None
depends_on = None


def _purge_all_tenant_content() -> None:
    """Hard-reset all competitor/analysis data for every workspace.

    Uses global deletes (not per-channel) because leaked/reparented rows may
    reference jobs/channels across workspace boundaries.
    """
    conn = op.get_bind()

    conn.execute(
        sa.text(
            """
            UPDATE ingestion_jobs
            SET status = 'cancelled',
                finished_at = COALESCE(finished_at, NOW()),
                error = COALESCE(error, 'cancelled by private isolation migration')
            WHERE status IN ('pending', 'running', 'retrying')
            """
        )
    )

    # Leaf → root, covering denormalized channel_id and job FKs
    for stmt in [
        "DELETE FROM comment_cluster_members",
        "DELETE FROM comment_clusters",
        "DELETE FROM comment_embeddings",
        "DELETE FROM comment_classifications",
        "DELETE FROM comments",
        "DELETE FROM comment_collections",
        "DELETE FROM thumbnail_analyses",
        "DELETE FROM thumbnail_assets",
        "DELETE FROM content_structure_sections",
        "DELETE FROM content_structure_summaries",
        "DELETE FROM content_analysis_chunks",
        "DELETE FROM content_analysis_runs",
        "DELETE FROM transcript_segments",
        "DELETE FROM transcripts",
        "DELETE FROM video_performance_metrics",
        "DELETE FROM video_snapshots",
        "DELETE FROM channel_baselines",
        "DELETE FROM channel_snapshots",
        "DELETE FROM api_raw_responses",
        "DELETE FROM api_usage",
        "DELETE FROM provider_runs",
        "DELETE FROM ingestion_jobs",
        "DELETE FROM videos",
        "DELETE FROM channels",
    ]:
        conn.execute(sa.text(stmt))


def upgrade() -> None:
    _purge_all_tenant_content()

    op.drop_constraint("uq_videos_youtube_id", "videos", type_="unique")
    op.create_unique_constraint(
        "uq_videos_channel_youtube",
        "videos",
        ["channel_id", "youtube_video_id"],
    )

    op.drop_constraint("uq_comments_youtube_id", "comments", type_="unique")
    op.create_unique_constraint(
        "uq_comments_video_youtube",
        "comments",
        ["video_id", "youtube_comment_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_comments_video_youtube", "comments", type_="unique")
    op.create_unique_constraint("uq_comments_youtube_id", "comments", ["youtube_comment_id"])

    op.drop_constraint("uq_videos_channel_youtube", "videos", type_="unique")
    op.create_unique_constraint("uq_videos_youtube_id", "videos", ["youtube_video_id"])
