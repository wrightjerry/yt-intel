"""Phase 8A production models — research / claims / creative brief."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ProductionProject(Base, TimestampMixin):
    __tablename__ = "production_projects"
    __table_args__ = (
        Index("ix_production_projects_workspace_id", "workspace_id"),
        Index("ix_production_projects_opportunity_id", "opportunity_candidate_id"),
        Index("ix_production_projects_ws_status", "workspace_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    opportunity_candidate_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunity_candidates.id"), nullable=False
    )
    title_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    current_stage: Mapped[str] = mapped_column(String(8), nullable=False, default="8a")
    research_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")

    creative_brief_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    story_architecture_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    competitor_analysis_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    research_gaps_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    original_angle_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_versions_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Phase 8B
    script_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    active_script_revision_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    # Phase 8C
    voice_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    active_voice_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    # Phase 8A freshness
    freshness_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unchecked")
    freshness_report_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class ProductionScriptRevision(Base, TimestampMixin):
    __tablename__ = "production_script_revisions"
    __table_args__ = (
        UniqueConstraint("project_id", "revision_number", name="uq_production_script_rev_num"),
        Index("ix_production_script_revisions_project_id", "project_id"),
        Index("ix_production_script_revisions_workspace_id", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_projects.id"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    beats_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    title_options_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    thumbnail_concepts_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    selected_title_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selected_thumb_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approx_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_versions_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Phase 8B long-form artifacts (architect, beats, edits, critic, duration) — NOT 8A story_architecture
    script_pipeline_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProductionVoiceRun(Base, TimestampMixin):
    __tablename__ = "production_voice_runs"
    __table_args__ = (
        Index("ix_production_voice_runs_project_id", "project_id"),
        Index("ix_production_voice_runs_workspace_id", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_projects.id"), nullable=False
    )
    script_revision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_script_revisions.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    voice_id: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    timeline_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    total_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    settings_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProductionAudioAsset(Base, TimestampMixin):
    __tablename__ = "production_audio_assets"
    __table_args__ = (
        Index("ix_production_audio_assets_project_id", "project_id"),
        Index("ix_production_audio_assets_voice_run_id", "voice_run_id"),
        Index("ix_production_audio_assets_workspace_id", "workspace_id"),
        UniqueConstraint("voice_run_id", "beat_id", name="uq_production_audio_run_beat"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_projects.id"), nullable=False
    )
    voice_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_voice_runs.id"), nullable=False
    )
    beat_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False, default="audio/mpeg")
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    elevenlabs_request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    narration_snapshot: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ProductionSource(Base, TimestampMixin):
    __tablename__ = "production_sources"
    __table_args__ = (
        UniqueConstraint("project_id", "content_hash", name="uq_production_sources_project_hash"),
        Index("ix_production_sources_project_id", "project_id"),
        Index("ix_production_sources_workspace_id", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_projects.id"), nullable=False
    )
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    publisher: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    source_quality: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class ProductionClaim(Base, TimestampMixin):
    __tablename__ = "production_claims"
    __table_args__ = (
        Index("ix_production_claims_project_id", "project_id"),
        Index("ix_production_claims_workspace_id", "workspace_id"),
        Index("ix_production_claims_script_usable", "project_id", "script_usable"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("production_projects.id"), nullable=False
    )
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    claim_type: Mapped[str] = mapped_column(String(32), nullable=False, default="fact")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="unsupported")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    script_usable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    contradicting_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Phase 8A freshness gate — VERIFIED ≠ CURRENT
    freshness_class: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    freshness_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unchecked")
    freshness_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    freshness_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    claim_family_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    superseded_by_claim_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    freshness_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
