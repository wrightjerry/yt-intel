"""Phase 8D assemble tables.

Revision ID: 022_production_8d
Revises: 021_production_8c
Create Date: 2026-09-26
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "022_production_8d"
down_revision = "021_production_8c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "production_projects",
        sa.Column("assemble_status", sa.String(32), nullable=False, server_default="pending"),
    )
    op.add_column(
        "production_projects",
        sa.Column("active_assemble_run_id", sa.String(36), nullable=True),
    )

    op.create_table(
        "production_assemble_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("production_projects.id"),
            nullable=False,
        ),
        sa.Column(
            "voice_run_id",
            sa.String(36),
            sa.ForeignKey("production_voice_runs.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("output_path", sa.Text(), nullable=True),
        sa.Column("content_type", sa.String(64), nullable=False, server_default="video/mp4"),
        sa.Column("byte_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "timeline_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "settings_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_production_assemble_runs_project_id", "production_assemble_runs", ["project_id"])
    op.create_index(
        "ix_production_assemble_runs_workspace_id", "production_assemble_runs", ["workspace_id"]
    )

    op.create_table(
        "production_scene_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("production_projects.id"),
            nullable=False,
        ),
        sa.Column(
            "assemble_run_id",
            sa.String(36),
            sa.ForeignKey("production_assemble_runs.id"),
            nullable=False,
        ),
        sa.Column("beat_id", sa.String(64), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("image_path", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("onscreen_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("assemble_run_id", "beat_id", name="uq_production_scene_run_beat"),
    )
    op.create_index("ix_production_scene_assets_project_id", "production_scene_assets", ["project_id"])
    op.create_index(
        "ix_production_scene_assets_assemble_run_id",
        "production_scene_assets",
        ["assemble_run_id"],
    )
    op.create_index(
        "ix_production_scene_assets_workspace_id", "production_scene_assets", ["workspace_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_production_scene_assets_workspace_id", table_name="production_scene_assets")
    op.drop_index("ix_production_scene_assets_assemble_run_id", table_name="production_scene_assets")
    op.drop_index("ix_production_scene_assets_project_id", table_name="production_scene_assets")
    op.drop_table("production_scene_assets")
    op.drop_index("ix_production_assemble_runs_workspace_id", table_name="production_assemble_runs")
    op.drop_index("ix_production_assemble_runs_project_id", table_name="production_assemble_runs")
    op.drop_table("production_assemble_runs")
    op.drop_column("production_projects", "active_assemble_run_id")
    op.drop_column("production_projects", "assemble_status")
