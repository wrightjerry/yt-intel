"""Phase 8A production tables.

Revision ID: 019_production_8a
Revises: 018_discovery_candidates
Create Date: 2026-09-24
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "019_production_8a"
down_revision = "018_discovery_candidates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "production_projects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "opportunity_candidate_id",
            sa.String(36),
            sa.ForeignKey("opportunity_candidates.id"),
            nullable=False,
        ),
        sa.Column("title_snapshot", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("current_stage", sa.String(8), nullable=False, server_default="8a"),
        sa.Column("research_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("creative_brief_json", postgresql.JSONB(), nullable=True),
        sa.Column("story_architecture_json", postgresql.JSONB(), nullable=True),
        sa.Column("competitor_analysis_json", postgresql.JSONB(), nullable=True),
        sa.Column("research_gaps_json", postgresql.JSONB(), nullable=True),
        sa.Column("original_angle_text", sa.Text(), nullable=True),
        sa.Column(
            "prompt_versions_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_production_projects_workspace_id", "production_projects", ["workspace_id"])
    op.create_index(
        "ix_production_projects_opportunity_id",
        "production_projects",
        ["opportunity_candidate_id"],
    )
    op.create_index(
        "ix_production_projects_ws_status",
        "production_projects",
        ["workspace_id", "status"],
    )

    op.create_table(
        "production_sources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("production_projects.id"),
            nullable=False,
        ),
        sa.Column("canonical_url", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("publisher", sa.Text(), nullable=True),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="other"),
        sa.Column("source_quality", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "raw_metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("project_id", "content_hash", name="uq_production_sources_project_hash"),
    )
    op.create_index("ix_production_sources_project_id", "production_sources", ["project_id"])
    op.create_index("ix_production_sources_workspace_id", "production_sources", ["workspace_id"])

    op.create_table(
        "production_claims",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("production_projects.id"),
            nullable=False,
        ),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("claim_type", sa.String(32), nullable=False, server_default="fact"),
        sa.Column("status", sa.String(32), nullable=False, server_default="unsupported"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("script_usable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "evidence_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "contradicting_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_production_claims_project_id", "production_claims", ["project_id"])
    op.create_index("ix_production_claims_workspace_id", "production_claims", ["workspace_id"])
    op.create_index(
        "ix_production_claims_script_usable",
        "production_claims",
        ["project_id", "script_usable"],
    )


def downgrade() -> None:
    op.drop_index("ix_production_claims_script_usable", table_name="production_claims")
    op.drop_index("ix_production_claims_workspace_id", table_name="production_claims")
    op.drop_index("ix_production_claims_project_id", table_name="production_claims")
    op.drop_table("production_claims")
    op.drop_index("ix_production_sources_workspace_id", table_name="production_sources")
    op.drop_index("ix_production_sources_project_id", table_name="production_sources")
    op.drop_table("production_sources")
    op.drop_index("ix_production_projects_ws_status", table_name="production_projects")
    op.drop_index("ix_production_projects_opportunity_id", table_name="production_projects")
    op.drop_index("ix_production_projects_workspace_id", table_name="production_projects")
    op.drop_table("production_projects")
