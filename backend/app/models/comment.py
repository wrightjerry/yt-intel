from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Comment(Base, TimestampMixin):
    __tablename__ = "comments"
    __table_args__ = (
        UniqueConstraint("video_id", "youtube_comment_id", name="uq_comments_video_youtube"),
        Index("ix_comments_video_id", "video_id"),
        Index("ix_comments_parent_youtube_id", "parent_youtube_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    youtube_comment_id: Mapped[str] = mapped_column(String(128), nullable=False)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    parent_youtube_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    author_display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_channel_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    text_raw: Mapped[str] = mapped_column(Text, nullable=False)
    text_normalized: Mapped[str | None] = mapped_column(Text, nullable=True)
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at_yt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reply_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_reply: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="youtube.data_api.v3")
    raw_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )

    video: Mapped["Video"] = relationship(back_populates="comments")
    classification: Mapped["CommentClassification | None"] = relationship(
        back_populates="comment", uselist=False
    )


class CommentCollection(Base, TimestampMixin):
    """Per-video comment ingest state. One row per video."""

    __tablename__ = "comment_collections"
    __table_args__ = (UniqueConstraint("video_id", name="uq_comment_collections_video_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    policy: Mapped[str | None] = mapped_column(String(32), nullable=True)
    orders: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    top_level_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reply_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    youtube_comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )

    video: Mapped["Video"] = relationship(back_populates="comment_collection")


class CommentClassification(Base, TimestampMixin):
    """AI labels for a stored comment. Never overwrites comment text."""

    __tablename__ = "comment_classifications"
    __table_args__ = (
        UniqueConstraint("comment_id", name="uq_comment_classifications_comment_id"),
        Index("ix_comment_classifications_video_id", "video_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    comment_id: Mapped[str] = mapped_column(String(36), ForeignKey("comments.id"), nullable=False)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    labels: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    topic: Mapped[str | None] = mapped_column(Text, nullable=True)
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    classified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )

    comment: Mapped["Comment"] = relationship(back_populates="classification")
