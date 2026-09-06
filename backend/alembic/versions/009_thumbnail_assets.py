"""Phase 5A: thumbnail_assets BYTEA store.

Revision ID: 009_thumbnail_assets
Revises: 008_content_structure
Create Date: 2026-09-06
"""

from alembic import op
import sqlalchemy as sa

revision = "009_thumbnail_assets"
down_revision = "008_content_structure"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "thumbnail_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("image_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("file_format", sa.String(32), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("image_hash", sa.String(64), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_thumbnail_assets_channel_id", "thumbnail_assets", ["channel_id"])
    op.create_index("ix_thumbnail_assets_video_id", "thumbnail_assets", ["video_id"])
    op.create_index("ix_thumbnail_assets_image_hash", "thumbnail_assets", ["image_hash"])
    op.create_index(
        "uq_thumbnail_assets_video_current",
        "thumbnail_assets",
        ["video_id"],
        unique=True,
        postgresql_where=sa.text("is_current IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index("uq_thumbnail_assets_video_current", table_name="thumbnail_assets")
    op.drop_index("ix_thumbnail_assets_image_hash", table_name="thumbnail_assets")
    op.drop_index("ix_thumbnail_assets_video_id", table_name="thumbnail_assets")
    op.drop_index("ix_thumbnail_assets_channel_id", table_name="thumbnail_assets")
    op.drop_table("thumbnail_assets")
