"""Drop Phase 8D assemble tables and columns.

Revision ID: 025_drop_production_8d
Revises: 024_claim_freshness
Create Date: 2026-10-03
"""

from alembic import op
import sqlalchemy as sa

revision = "025_drop_production_8d"
down_revision = "024_claim_freshness"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS production_scene_assets CASCADE")
    op.execute("DROP TABLE IF EXISTS production_assemble_runs CASCADE")
    op.execute("ALTER TABLE production_projects DROP COLUMN IF EXISTS active_assemble_run_id")
    op.execute("ALTER TABLE production_projects DROP COLUMN IF EXISTS assemble_status")


def downgrade() -> None:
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
        sa.Column("timeline_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("settings_json", sa.JSON(), nullable=False, server_default="{}"),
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
