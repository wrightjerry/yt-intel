"""Multi-tenant workspaces + tenant FKs on channels/jobs/usage.

Revision ID: 011_workspaces
Revises: 010_thumbnail_analyses
Create Date: 2026-09-08
"""

from alembic import op
import sqlalchemy as sa

revision = "011_workspaces"
down_revision = "010_thumbnail_analyses"
branch_labels = None
depends_on = None

LEGACY_WORKSPACE_ID = "00000000-0000-0000-0000-000000000001"


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "workspace_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="owner"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_user"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])

    op.execute(
        sa.text(
            "INSERT INTO workspaces (id, name) VALUES (:id, :name)"
        ).bindparams(id=LEGACY_WORKSPACE_ID, name="Legacy")
    )

    op.add_column("channels", sa.Column("workspace_id", sa.String(36), nullable=True))
    op.add_column("ingestion_jobs", sa.Column("workspace_id", sa.String(36), nullable=True))
    op.add_column("api_usage", sa.Column("workspace_id", sa.String(36), nullable=True))

    op.execute(
        sa.text("UPDATE channels SET workspace_id = :wid").bindparams(wid=LEGACY_WORKSPACE_ID)
    )
    op.execute(
        sa.text("UPDATE ingestion_jobs SET workspace_id = :wid").bindparams(wid=LEGACY_WORKSPACE_ID)
    )
    op.execute(
        sa.text("UPDATE api_usage SET workspace_id = :wid").bindparams(wid=LEGACY_WORKSPACE_ID)
    )

    op.alter_column("channels", "workspace_id", nullable=False)
    op.alter_column("ingestion_jobs", "workspace_id", nullable=False)

    op.create_foreign_key(
        "fk_channels_workspace",
        "channels",
        "workspaces",
        ["workspace_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_ingestion_jobs_workspace",
        "ingestion_jobs",
        "workspaces",
        ["workspace_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_api_usage_workspace",
        "api_usage",
        "workspaces",
        ["workspace_id"],
        ["id"],
    )

    op.create_index("ix_channels_workspace_id", "channels", ["workspace_id"])
    op.create_index("ix_ingestion_jobs_workspace_id", "ingestion_jobs", ["workspace_id"])
    op.create_index("ix_api_usage_workspace_id", "api_usage", ["workspace_id"])

    # Drop global uniqueness on youtube_channel_id (constraint + unique index from 001).
    op.drop_constraint("channels_youtube_channel_id_key", "channels", type_="unique")
    op.drop_index("ix_channels_youtube_channel_id", table_name="channels")
    op.create_index("ix_channels_youtube_channel_id", "channels", ["youtube_channel_id"])
    op.create_unique_constraint(
        "uq_channels_workspace_youtube",
        "channels",
        ["workspace_id", "youtube_channel_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_channels_workspace_youtube", "channels", type_="unique")
    op.drop_index("ix_channels_youtube_channel_id", table_name="channels")
    op.create_index(
        "ix_channels_youtube_channel_id",
        "channels",
        ["youtube_channel_id"],
        unique=True,
    )
    op.create_unique_constraint(
        "channels_youtube_channel_id_key",
        "channels",
        ["youtube_channel_id"],
    )

    op.drop_constraint("fk_api_usage_workspace", "api_usage", type_="foreignkey")
    op.drop_constraint("fk_ingestion_jobs_workspace", "ingestion_jobs", type_="foreignkey")
    op.drop_constraint("fk_channels_workspace", "channels", type_="foreignkey")
    op.drop_index("ix_api_usage_workspace_id", table_name="api_usage")
    op.drop_index("ix_ingestion_jobs_workspace_id", table_name="ingestion_jobs")
    op.drop_index("ix_channels_workspace_id", table_name="channels")

    op.drop_column("api_usage", "workspace_id")
    op.drop_column("ingestion_jobs", "workspace_id")
    op.drop_column("channels", "workspace_id")

    op.drop_index("ix_workspace_members_user_id", table_name="workspace_members")
    op.drop_index("ix_workspace_members_workspace_id", table_name="workspace_members")
    op.drop_table("workspace_members")
    op.drop_table("workspaces")
