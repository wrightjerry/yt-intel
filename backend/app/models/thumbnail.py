from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ThumbnailAsset(Base):
    """Stored original thumbnail bytes. Never AI-modified; never overwrites videos.thumbnail_url."""

    __tablename__ = "thumbnail_assets"
    __table_args__ = (
        Index("ix_thumbnail_assets_channel_id", "channel_id"),
        Index("ix_thumbnail_assets_video_id", "video_id"),
        Index("ix_thumbnail_assets_image_hash", "image_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    image_bytes: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    file_format: Mapped[str] = mapped_column(String(32), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    image_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="youtube_cdn")
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ThumbnailAnalysis(Base, TimestampMixin):
    """Vision extract for a stored thumbnail. Cache key: image_hash + prompt_version + model."""

    __tablename__ = "thumbnail_analyses"
    __table_args__ = (
        Index("ix_thumbnail_analyses_channel_id", "channel_id"),
        Index("ix_thumbnail_analyses_video_id", "video_id"),
        Index("ix_thumbnail_analyses_asset_id", "asset_id"),
        Index("ix_thumbnail_analyses_cache", "image_hash", "prompt_version", "model"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    asset_id: Mapped[str] = mapped_column(String(36), ForeignKey("thumbnail_assets.id"), nullable=False)
    image_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    analysis_version: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    visible_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    text_word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_density: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    numbers_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    currency_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    percent_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    face_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    face_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    logo_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    brand_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    primary_brands_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    primary_subject: Mapped[str] = mapped_column(String(64), nullable=False)
    secondary_subjects_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    layout: Mapped[str] = mapped_column(String(64), nullable=False)
    split_screen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    visual_conflict: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_emotion: Mapped[str] = mapped_column(String(64), nullable=False)
    secondary_emotions_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    primary_archetype: Mapped[str] = mapped_column(String(64), nullable=False)
    secondary_archetype: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title_thumb_relationship: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
