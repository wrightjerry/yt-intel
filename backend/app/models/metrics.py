from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ChannelBaseline(Base):
    __tablename__ = "channel_baselines"
    __table_args__ = (
        UniqueConstraint(
            "channel_id", "reference_group", "calculation_version", name="uq_channel_baseline"
        ),
        Index("ix_channel_baselines_channel_id", "channel_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    reference_group: Mapped[str] = mapped_column(String(32), nullable=False)
    video_count: Mapped[int] = mapped_column(Integer, nullable=False)
    median_views: Mapped[float | None] = mapped_column(Float, nullable=True)
    mean_views: Mapped[float | None] = mapped_column(Float, nullable=True)
    stddev_views: Mapped[float | None] = mapped_column(Float, nullable=True)
    mad_views: Mapped[float | None] = mapped_column(Float, nullable=True)
    calculation_version: Mapped[str] = mapped_column(String(32), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VideoPerformanceMetric(Base):
    __tablename__ = "video_performance_metrics"
    __table_args__ = (
        UniqueConstraint(
            "video_id", "reference_group", "calculation_version", name="uq_video_perf"
        ),
        Index("ix_video_performance_metrics_video_id", "video_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    reference_group: Mapped[str] = mapped_column(String(32), nullable=False)
    relative_performance: Mapped[float | None] = mapped_column(Float, nullable=True)
    percentile_rank: Mapped[float | None] = mapped_column(Float, nullable=True)
    z_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    robust_z_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    performance_bucket: Mapped[str | None] = mapped_column(String(32), nullable=True)
    age_bucket: Mapped[str | None] = mapped_column(String(16), nullable=True)
    age_bucket_relative_performance: Mapped[float | None] = mapped_column(Float, nullable=True)
    subscriber_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    calculation_version: Mapped[str] = mapped_column(String(32), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    video: Mapped["Video"] = relationship(back_populates="performance")
