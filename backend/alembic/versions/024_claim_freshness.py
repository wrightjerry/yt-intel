"""Phase 8A claim freshness fields.

Revision ID: 024_claim_freshness
Revises: 023_script_pipeline_json
Create Date: 2026-09-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "024_claim_freshness"
down_revision = "023_script_pipeline_json"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "production_claims",
        sa.Column(
            "freshness_class",
            sa.String(32),
            nullable=False,
            server_default="other",
        ),
    )
    op.add_column(
        "production_claims",
        sa.Column(
            "freshness_status",
            sa.String(32),
            nullable=False,
            server_default="unchecked",
        ),
    )
    op.add_column(
        "production_claims",
        sa.Column("freshness_checked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "production_claims",
        sa.Column("freshness_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "production_claims",
        sa.Column("claim_family_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "production_claims",
        sa.Column("superseded_by_claim_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "production_claims",
        sa.Column(
            "freshness_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_index(
        "ix_production_claims_freshness_status",
        "production_claims",
        ["project_id", "freshness_status"],
    )

    op.add_column(
        "production_projects",
        sa.Column(
            "freshness_report_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "production_projects",
        sa.Column(
            "freshness_status",
            sa.String(32),
            nullable=False,
            server_default="unchecked",
        ),
    )


def downgrade() -> None:
    op.drop_column("production_projects", "freshness_status")
    op.drop_column("production_projects", "freshness_report_json")
    op.drop_index("ix_production_claims_freshness_status", table_name="production_claims")
    op.drop_column("production_claims", "freshness_json")
    op.drop_column("production_claims", "superseded_by_claim_id")
    op.drop_column("production_claims", "claim_family_id")
    op.drop_column("production_claims", "freshness_notes")
    op.drop_column("production_claims", "freshness_checked_at")
    op.drop_column("production_claims", "freshness_status")
    op.drop_column("production_claims", "freshness_class")
