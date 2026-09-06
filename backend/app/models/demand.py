from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class CommentEmbedding(Base, TimestampMixin):
    """Voyage vector for one classified comment in one demand family."""

    __tablename__ = "comment_embeddings"
    __table_args__ = (
        UniqueConstraint("comment_id", "family", name="uq_comment_embeddings_comment_family"),
        Index("ix_comment_embeddings_channel_family", "channel_id", "family"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    comment_id: Mapped[str] = mapped_column(String(36), ForeignKey("comments.id"), nullable=False)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    family: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    embedding: Mapped[list] = mapped_column(JSONB, nullable=False)
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )


class CommentCluster(Base, TimestampMixin):
    """Channel-level demand or pushback cluster. Derived, not a YouTube fact."""

    __tablename__ = "comment_clusters"
    __table_args__ = (Index("ix_comment_clusters_channel_family", "channel_id", "family"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    family: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    video_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    like_sum: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id"), nullable=True
    )


class CommentClusterMember(Base):
    __tablename__ = "comment_cluster_members"
    __table_args__ = (
        UniqueConstraint("cluster_id", "comment_id", name="uq_comment_cluster_members"),
        Index("ix_comment_cluster_members_comment_id", "comment_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    cluster_id: Mapped[str] = mapped_column(String(36), ForeignKey("comment_clusters.id"), nullable=False)
    comment_id: Mapped[str] = mapped_column(String(36), ForeignKey("comments.id"), nullable=False)
    embedding_id: Mapped[str] = mapped_column(String(36), ForeignKey("comment_embeddings.id"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
