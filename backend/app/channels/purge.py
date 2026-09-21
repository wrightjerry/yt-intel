"""Hard-delete a channel and every row that depends on it.

FKs have no ON DELETE CASCADE, so children must be removed in dependency order.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Channel, IngestionJob

ACTIVE_JOB = frozenset({"pending", "running", "retrying"})


class ChannelBusyError(Exception):
    """Raised when the channel still has queued/running/retrying jobs."""

    def __init__(self, channel_id: str, active_count: int):
        self.channel_id = channel_id
        self.active_count = active_count
        super().__init__(
            f"Channel has {active_count} active job(s); wait for them to finish or clear settled jobs first"
        )


def active_job_count(db: Session, channel_id: str) -> int:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .count()
    )


def purge_channel(db: Session, channel: Channel) -> None:
    """Delete channel and all related data. Caller must commit.

    Raises ChannelBusyError if any job for this channel is pending/running/retrying.
    """
    busy = active_job_count(db, channel.id)
    if busy:
        raise ChannelBusyError(channel.id, busy)

    cid = channel.id
    params = {"cid": cid}

    # Demand / comments (leaf → root)
    db.execute(
        text(
            "DELETE FROM comment_cluster_members WHERE cluster_id IN "
            "(SELECT id FROM comment_clusters WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(text("DELETE FROM comment_clusters WHERE channel_id = :cid"), params)
    db.execute(text("DELETE FROM comment_embeddings WHERE channel_id = :cid"), params)
    db.execute(
        text(
            "DELETE FROM comment_classifications WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM comments WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM comment_collections WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid)"
        ),
        params,
    )

    # Thumbnails
    db.execute(text("DELETE FROM thumbnail_analyses WHERE channel_id = :cid"), params)
    db.execute(text("DELETE FROM thumbnail_assets WHERE channel_id = :cid"), params)

    # Frameworks / content structure
    db.execute(
        text(
            "DELETE FROM content_structure_sections WHERE run_id IN "
            "(SELECT id FROM content_analysis_runs WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(text("DELETE FROM content_structure_summaries WHERE channel_id = :cid"), params)
    db.execute(
        text(
            "DELETE FROM content_analysis_chunks WHERE run_id IN "
            "(SELECT id FROM content_analysis_runs WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(text("DELETE FROM content_analysis_runs WHERE channel_id = :cid"), params)

    # Transcripts
    db.execute(
        text(
            "DELETE FROM transcript_segments WHERE transcript_id IN "
            "(SELECT id FROM transcripts WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid))"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM transcripts WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid)"
        ),
        params,
    )

    # Video metrics / snapshots / videos
    db.execute(
        text(
            "DELETE FROM video_performance_metrics WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM video_snapshots WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id = :cid)"
        ),
        params,
    )

    # Channel-level facts
    db.execute(text("DELETE FROM channel_baselines WHERE channel_id = :cid"), params)
    db.execute(text("DELETE FROM channel_snapshots WHERE channel_id = :cid"), params)

    # Job-linked rows, then jobs, then videos + channel.
    # Keep api_usage rows (quota ledger): only detach the job FK so Google spend
    # still counts after the channel is gone.
    db.execute(
        text(
            "DELETE FROM api_raw_responses WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(
        text(
            "UPDATE api_usage SET ingestion_job_id = NULL WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM provider_runs WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE channel_id = :cid)"
        ),
        params,
    )
    db.execute(text("DELETE FROM ingestion_jobs WHERE channel_id = :cid"), params)
    db.execute(text("DELETE FROM videos WHERE channel_id = :cid"), params)
    db.execute(text("DELETE FROM channels WHERE id = :cid"), params)
    db.flush()
