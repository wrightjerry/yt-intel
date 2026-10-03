"""Phase 8B production tables — script revisions.

Revision ID: 020_production_8b
Revises: 019_production_8a
Create Date: 2026-09-24
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "020_production_8b"
down_revision = "019_production_8a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "production_projects",
        sa.Column("script_status", sa.String(32), nullable=False, server_default="pending"),
    )
    op.add_column(
        "production_projects",
        sa.Column("active_script_revision_id", sa.String(36), nullable=True),
    )

    op.create_table(
        "production_script_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("production_projects.id"),
            nullable=False,
        ),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column(
            "beats_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "title_options_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "thumbnail_concepts_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("selected_title_index", sa.Integer(), nullable=True),
        sa.Column("selected_thumb_index", sa.Integer(), nullable=True),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approx_duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column(
            "prompt_versions_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("project_id", "revision_number", name="uq_production_script_rev_num"),
    )
    op.create_index(
        "ix_production_script_revisions_project_id",
        "production_script_revisions",
        ["project_id"],
    )
    op.create_index(
        "ix_production_script_revisions_workspace_id",
        "production_script_revisions",
        ["workspace_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_production_script_revisions_workspace_id", table_name="production_script_revisions")
    op.drop_index("ix_production_script_revisions_project_id", table_name="production_script_revisions")
    op.drop_table("production_script_revisions")
    op.drop_column("production_projects", "active_script_revision_id")
    op.drop_column("production_projects", "script_status")
