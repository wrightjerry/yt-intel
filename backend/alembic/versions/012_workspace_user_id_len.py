"""Widen workspace_members.user_id for auth provider ids.

Revision ID: 012_workspace_user_id_len
Revises: 011_workspaces
Create Date: 2026-09-08
"""

from alembic import op
import sqlalchemy as sa

revision = "012_workspace_user_id_len"
down_revision = "011_workspaces"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "workspace_members",
        "user_id",
        existing_type=sa.String(36),
        type_=sa.String(64),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "workspace_members",
        "user_id",
        existing_type=sa.String(64),
        type_=sa.String(36),
        existing_nullable=False,
    )
