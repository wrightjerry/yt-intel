"""Phase 5B: thumbnail_analyses vision extract.

Revision ID: 010_thumbnail_analyses
Revises: 009_thumbnail_assets
Create Date: 2026-09-06
"""

from alembic import op
import sqlalchemy as sa

revision = "010_thumbnail_analyses"
down_revision = "009_thumbnail_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "thumbnail_analyses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("thumbnail_assets.id"), nullable=False),
        sa.Column("image_hash", sa.String(64), nullable=False),
        sa.Column("analysis_version", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("visible_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("text_word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("text_char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("text_density", sa.String(32), nullable=False, server_default="none"),
        sa.Column("numbers_present", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("currency_present", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("percent_present", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("face_present", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("face_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("logo_present", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("brand_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("primary_brands_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("primary_subject", sa.String(64), nullable=False),
        sa.Column("secondary_subjects_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("layout", sa.String(64), nullable=False),
        sa.Column("split_screen", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("visual_conflict", sa.String(64), nullable=False),
        sa.Column("primary_emotion", sa.String(64), nullable=False),
        sa.Column("secondary_emotions_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("primary_archetype", sa.String(64), nullable=False),
        sa.Column("secondary_archetype", sa.String(64), nullable=True),
        sa.Column("title_thumb_relationship", sa.String(64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("evidence_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("raw_json", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_thumbnail_analyses_channel_id", "thumbnail_analyses", ["channel_id"])
    op.create_index("ix_thumbnail_analyses_video_id", "thumbnail_analyses", ["video_id"])
    op.create_index("ix_thumbnail_analyses_asset_id", "thumbnail_analyses", ["asset_id"])
    op.create_index(
        "ix_thumbnail_analyses_cache",
        "thumbnail_analyses",
        ["image_hash", "prompt_version", "model"],
    )


def downgrade() -> None:
    op.drop_index("ix_thumbnail_analyses_cache", table_name="thumbnail_analyses")
    op.drop_index("ix_thumbnail_analyses_asset_id", table_name="thumbnail_analyses")
    op.drop_index("ix_thumbnail_analyses_video_id", table_name="thumbnail_analyses")
    op.drop_index("ix_thumbnail_analyses_channel_id", table_name="thumbnail_analyses")
    op.drop_table("thumbnail_analyses")
