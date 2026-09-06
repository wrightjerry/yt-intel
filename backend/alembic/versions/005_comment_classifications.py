"""Phase 3B: per-comment Claude classifications.

Revision ID: 005_comment_classifications
Revises: 004_comments
Create Date: 2026-09-02
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "005_comment_classifications"
down_revision = "004_comments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "comment_classifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("comment_id", sa.String(36), sa.ForeignKey("comments.id"), nullable=False),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("labels", postgresql.JSONB(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=True),
        sa.Column("question", sa.Text(), nullable=True),
        sa.Column("missing_info", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("classified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=True),
        sa.Column("ingestion_job_id", sa.String(36), sa.ForeignKey("ingestion_jobs.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("comment_id", name="uq_comment_classifications_comment_id"),
    )
    op.create_index("ix_comment_classifications_video_id", "comment_classifications", ["video_id"])


def downgrade() -> None:
    op.drop_index("ix_comment_classifications_video_id", table_name="comment_classifications")
    op.drop_table("comment_classifications")
