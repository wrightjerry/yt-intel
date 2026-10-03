"""Phase 8B long-form — script_pipeline_json on revisions.

Revision ID: 023_script_pipeline_json
Revises: 022_production_8d
Create Date: 2026-09-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "023_script_pipeline_json"
down_revision = "022_production_8d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "production_script_revisions",
        sa.Column(
            "script_pipeline_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("production_script_revisions", "script_pipeline_json")
