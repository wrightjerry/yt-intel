"""Phase 7 discovery candidates (YouTube search + DataForSEO).

Revision ID: 018_discovery_candidates
Revises: 017_opp_families_watch
Create Date: 2026-09-23
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "018_discovery_candidates"
down_revision = "017_opp_families_watch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discovery_candidates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("canonical_key", sa.String(64), nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=True),
        sa.Column("angle", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("why_now", sa.Text(), nullable=True),
        sa.Column("economic_mechanism", sa.Text(), nullable=True),
        sa.Column("content_type", sa.String(16), nullable=False, server_default="timely"),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("trend_json", postgresql.JSONB(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("relevance_score", sa.Float(), nullable=True),
        sa.Column("novelty_score", sa.Float(), nullable=True),
        sa.Column("embedding", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "canonical_key", name="uq_discovery_candidates_ws_key"),
    )
    op.create_index("ix_discovery_candidates_workspace_id", "discovery_candidates", ["workspace_id"])
    op.create_index(
        "ix_discovery_candidates_ws_status",
        "discovery_candidates",
        ["workspace_id", "status"],
    )
    op.create_index(
        "ix_discovery_candidates_ws_content_type",
        "discovery_candidates",
        ["workspace_id", "content_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_discovery_candidates_ws_content_type", table_name="discovery_candidates")
    op.drop_index("ix_discovery_candidates_ws_status", table_name="discovery_candidates")
    op.drop_index("ix_discovery_candidates_workspace_id", table_name="discovery_candidates")
    op.drop_table("discovery_candidates")
