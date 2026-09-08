from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Channel, IngestionJob

THUMBNAIL_ANALYZE_JOB = "analyze_thumbnail"


def assert_can_add_channel(db: Session, workspace_id: str, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    count = (
        db.query(func.count(Channel.id))
        .filter(Channel.workspace_id == workspace_id, Channel.archived_at.is_(None))
        .scalar()
        or 0
    )
    if count >= settings.workspace_max_channels:
        raise HTTPException(
            429,
            f"Channel limit reached ({settings.workspace_max_channels} per workspace)",
        )


def _jobs_today(db: Session, workspace_id: str, *, job_type: str | None = None) -> int:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    q = db.query(func.count(IngestionJob.id)).filter(
        IngestionJob.workspace_id == workspace_id,
        IngestionJob.created_at >= start,
        IngestionJob.status != "cleared",
    )
    if job_type:
        q = q.filter(IngestionJob.job_type == job_type)
    return int(q.scalar() or 0)


def assert_can_enqueue_job(db: Session, workspace_id: str, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    if _jobs_today(db, workspace_id) >= settings.workspace_max_jobs_per_day:
        raise HTTPException(
            429,
            f"Daily job limit reached ({settings.workspace_max_jobs_per_day} per workspace)",
        )


def assert_can_enqueue_thumbnail_analyze(
    db: Session, workspace_id: str, settings: Settings | None = None
) -> None:
    settings = settings or get_settings()
    assert_can_enqueue_job(db, workspace_id, settings=settings)
    n = _jobs_today(db, workspace_id, job_type=THUMBNAIL_ANALYZE_JOB)
    if n >= settings.workspace_max_thumbnail_analyze_per_day:
        raise HTTPException(
            429,
            f"Daily thumbnail analyze limit reached "
            f"({settings.workspace_max_thumbnail_analyze_per_day} per workspace)",
        )
