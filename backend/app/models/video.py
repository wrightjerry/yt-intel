from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Video(Base, TimestampMixin):
    __tablename__ = "videos"
    __table_args__ = (
        Index("ix_videos_channel_id", "channel_id"),
        Index("ix_videos_published_at", "published_at"),
        UniqueConstraint("channel_id", "youtube_video_id", name="uq_videos_channel_youtube"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    youtube_video_id: Mapped[str] = mapped_column(String(16), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)

    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_iso: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_short: Mapped[bool] = mapped_column(Boolean, default=False)
    content_format: Mapped[str] = mapped_column(String(32), default="unknown")
    category_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    tags: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    default_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    default_audio_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    live_broadcast_content: Mapped[str | None] = mapped_column(String(32), nullable=True)
    privacy_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    embeddable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    topic_categories: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    view_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    like_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    stats_collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    age_in_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    views_per_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    likes_per_1000_views: Mapped[float | None] = mapped_column(Float, nullable=True)
    comments_per_1000_views: Mapped[float | None] = mapped_column(Float, nullable=True)
    engagement_proxy: Mapped[float | None] = mapped_column(Float, nullable=True)

    title_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title_word_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title_contains_number: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    title_contains_currency: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    title_contains_question: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    title_contains_negative_language: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    title_contains_positive_language: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    availability: Mapped[str] = mapped_column(String(32), default="public")

    channel: Mapped["Channel"] = relationship(back_populates="videos")
    performance: Mapped[list["VideoPerformanceMetric"]] = relationship(back_populates="video")
    transcript: Mapped["Transcript | None"] = relationship(back_populates="video", uselist=False)
    comments: Mapped[list["Comment"]] = relationship(back_populates="video")
    comment_collection: Mapped["CommentCollection | None"] = relationship(
        back_populates="video", uselist=False
    )


class VideoSnapshot(Base):
    __tablename__ = "video_snapshots"
    __table_args__ = (
        UniqueConstraint("video_id", "observed_at", "ingestion_job_id", name="uq_video_snap_job"),
        Index("ix_video_snapshots_video_id", "video_id"),
        Index("ix_video_snapshots_observed_at", "observed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    view_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    like_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    channel_subscriber_count_at_observation: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="youtube")
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )
