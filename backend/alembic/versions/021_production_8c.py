"""Phase 8C voice tables.

Revision ID: 021_production_8c
Revises: 020_production_8b
Create Date: 2026-09-25
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "021_production_8c"
down_revision = "020_production_8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "production_projects",
        sa.Column("voice_status", sa.String(32), nullable=False, server_default="pending"),
    )
    op.add_column(
        "production_projects",
        sa.Column("active_voice_run_id", sa.String(36), nullable=True),
    )

    op.create_table(
        "production_voice_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("production_projects.id"),
            nullable=False,
        ),
        sa.Column(
            "script_revision_id",
            sa.String(36),
            sa.ForeignKey("production_script_revisions.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("voice_id", sa.String(64), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column(
            "timeline_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("total_duration_ms", sa.Integer(), nullable=False, server_default="0"),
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
    op.create_index("ix_production_voice_runs_project_id", "production_voice_runs", ["project_id"])
    op.create_index(
        "ix_production_voice_runs_workspace_id", "production_voice_runs", ["workspace_id"]
    )

    op.create_table(
        "production_audio_assets",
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
        sa.Column("beat_id", sa.String(64), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("content_type", sa.String(64), nullable=False, server_default="audio/mpeg"),
        sa.Column("byte_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("elevenlabs_request_id", sa.String(128), nullable=True),
        sa.Column("narration_snapshot", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("voice_run_id", "beat_id", name="uq_production_audio_run_beat"),
    )
    op.create_index("ix_production_audio_assets_project_id", "production_audio_assets", ["project_id"])
    op.create_index(
        "ix_production_audio_assets_voice_run_id", "production_audio_assets", ["voice_run_id"]
    )
    op.create_index(
        "ix_production_audio_assets_workspace_id", "production_audio_assets", ["workspace_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_production_audio_assets_workspace_id", table_name="production_audio_assets")
    op.drop_index("ix_production_audio_assets_voice_run_id", table_name="production_audio_assets")
    op.drop_index("ix_production_audio_assets_project_id", table_name="production_audio_assets")
    op.drop_table("production_audio_assets")
    op.drop_index("ix_production_voice_runs_workspace_id", table_name="production_voice_runs")
    op.drop_index("ix_production_voice_runs_project_id", table_name="production_voice_runs")
    op.drop_table("production_voice_runs")
    op.drop_column("production_projects", "active_voice_run_id")
    op.drop_column("production_projects", "voice_status")
