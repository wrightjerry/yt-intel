"""Phase 7A opportunity models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class OpportunityCandidate(Base, TimestampMixin):
    __tablename__ = "opportunity_candidates"
    __table_args__ = (
        UniqueConstraint("workspace_id", "canonical_key", name="uq_opportunity_candidates_ws_key"),
        Index("ix_opportunity_candidates_workspace_id", "workspace_id"),
        Index("ix_opportunity_candidates_score", "workspace_id", "opportunity_score"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    canonical_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    primary_source_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    primary_source_ref: Mapped[str] = mapped_column(String(256), nullable=False)
    gap_kinds: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    angle_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    demand_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    performance_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    supply_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    saturation_risk: Mapped[float | None] = mapped_column(Float, nullable=True)
    momentum_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    audience_gap_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    emerging_signal_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    novelty_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    framework_fit: Mapped[float | None] = mapped_column(Float, nullable=True)
    packaging_fit: Mapped[float | None] = mapped_column(Float, nullable=True)
    evergreen_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    timeliness_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    opportunity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_profile: Mapped[str] = mapped_column(String(32), nullable=False, default="balanced")

    generality: Mapped[str | None] = mapped_column(String(32), nullable=True)
    channel_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence_n: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    negatives: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    differentiation_notes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    components_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    taxonomy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    scoring_version: Mapped[str] = mapped_column(String(64), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    family_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_family_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    family_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class OpportunityEvidence(Base):
    __tablename__ = "opportunity_evidence"
    __table_args__ = (Index("ix_opportunity_evidence_opportunity_id", "opportunity_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunity_candidates.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    ref_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OpportunityScoreHistory(Base):
    __tablename__ = "opportunity_score_history"
    __table_args__ = (Index("ix_opportunity_score_history_opp_calc", "opportunity_id", "calculated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunity_candidates.id"), nullable=False
    )
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scoring_version: Mapped[str] = mapped_column(String(64), nullable=False)
    weight_profile: Mapped[str] = mapped_column(String(32), nullable=False)
    scores: Mapped[dict] = mapped_column(JSONB, nullable=False)


class OpportunityWatchlist(Base):
    __tablename__ = "opportunity_watchlist"
    __table_args__ = (
        UniqueConstraint("workspace_id", "opportunity_id", name="uq_opportunity_watchlist_ws_opp"),
        Index("ix_opportunity_watchlist_workspace_id", "workspace_id"),
        Index("ix_opportunity_watchlist_opportunity_id", "opportunity_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False)
    opportunity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("opportunity_candidates.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
