"""Phase 3C: comment embeddings and channel demand clusters.

Revision ID: 006_comment_demand
Revises: 005_comment_classifications
Create Date: 2026-09-02
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "006_comment_demand"
down_revision = "005_comment_classifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "comment_embeddings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("comment_id", sa.String(36), sa.ForeignKey("comments.id"), nullable=False),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("family", sa.String(32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("embedding", postgresql.JSONB(), nullable=False),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("comment_id", "family", name="uq_comment_embeddings_comment_family"),
    )
    op.create_index(
        "ix_comment_embeddings_channel_family", "comment_embeddings", ["channel_id", "family"]
    )
    op.create_table(
        "comment_clusters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("family", sa.String(32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("comment_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("video_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("like_sum", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_comment_clusters_channel_family", "comment_clusters", ["channel_id", "family"]
    )
    op.create_table(
        "comment_cluster_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("cluster_id", sa.String(36), sa.ForeignKey("comment_clusters.id"), nullable=False),
        sa.Column("comment_id", sa.String(36), sa.ForeignKey("comments.id"), nullable=False),
        sa.Column("embedding_id", sa.String(36), sa.ForeignKey("comment_embeddings.id"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.UniqueConstraint("cluster_id", "comment_id", name="uq_comment_cluster_members"),
    )
    op.create_index("ix_comment_cluster_members_comment_id", "comment_cluster_members", ["comment_id"])


def downgrade() -> None:
    op.drop_index("ix_comment_cluster_members_comment_id", table_name="comment_cluster_members")
    op.drop_table("comment_cluster_members")
    op.drop_index("ix_comment_clusters_channel_family", table_name="comment_clusters")
    op.drop_table("comment_clusters")
    op.drop_index("ix_comment_embeddings_channel_family", table_name="comment_embeddings")
    op.drop_table("comment_embeddings")
