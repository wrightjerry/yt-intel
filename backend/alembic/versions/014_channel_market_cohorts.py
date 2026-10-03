"""Phase 6A: channel_market_cohorts.

Revision ID: 014_channel_market_cohorts
Revises: 013_private_video_isolation
Create Date: 2026-09-21
"""

from alembic import op
import sqlalchemy as sa

revision = "014_channel_market_cohorts"
down_revision = "013_private_video_isolation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "channel_market_cohorts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("cohort", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "channel_id", name="uq_channel_market_cohorts_ws_ch"),
    )
    op.create_index("ix_channel_market_cohorts_workspace_id", "channel_market_cohorts", ["workspace_id"])
    op.create_index("ix_channel_market_cohorts_channel_id", "channel_market_cohorts", ["channel_id"])


def downgrade() -> None:
    op.drop_index("ix_channel_market_cohorts_channel_id", table_name="channel_market_cohorts")
    op.drop_index("ix_channel_market_cohorts_workspace_id", table_name="channel_market_cohorts")
    op.drop_table("channel_market_cohorts")
