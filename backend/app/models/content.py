from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ContentAnalysisRun(Base, TimestampMixin):
    """Derived content reverse-engineering run. Never overwrites transcript facts."""

    __tablename__ = "content_analysis_runs"
    __table_args__ = (
        UniqueConstraint("video_id", "analysis_version", name="uq_content_analysis_runs_video_version"),
        Index("ix_content_analysis_runs_channel_id", "channel_id"),
        Index("ix_content_analysis_runs_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    transcript_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("transcripts.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    analysis_version: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    word_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )


class ContentAnalysisChunk(Base):
    __tablename__ = "content_analysis_chunks"
    __table_args__ = (
        UniqueConstraint("run_id", "chunk_index", name="uq_content_analysis_chunks_run_index"),
        Index("ix_content_analysis_chunks_run_id", "run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("content_analysis_runs.id"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text: Mapped[str] = mapped_column(Text, nullable=False)


class ContentStructureSummary(Base, TimestampMixin):
    __tablename__ = "content_structure_summaries"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_content_structure_summaries_run"),
        Index("ix_content_structure_summaries_channel_id", "channel_id"),
        Index("ix_content_structure_summaries_video_id", "video_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("content_analysis_runs.id"), nullable=False)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    archetype: Mapped[str] = mapped_column(String(64), nullable=False)
    archetype_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    first_stake_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    first_stake_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    conflict_peak_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    conflict_peak_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    reveal_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    reveal_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class ContentStructureSection(Base):
    __tablename__ = "content_structure_sections"
    __table_args__ = (
        UniqueConstraint("run_id", "section_index", name="uq_content_structure_sections_run_index"),
        Index("ix_content_structure_sections_run_id", "run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("content_analysis_runs.id"), nullable=False)
    section_index: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    pct_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    function_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    devices_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    evidence_quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
