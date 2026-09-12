from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import ApiUsage, Channel, IngestionJob
from app.services.youtube.quota import youtube_quota_day_start

THUMBNAIL_ANALYZE_JOB = "analyze_thumbnail"

QuotaBlockReason = Literal["workspace", "project"]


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


def youtube_units_used(
    db: Session,
    *,
    since: datetime | None = None,
    workspace_id: str | None = None,
) -> int:
    since = since or youtube_quota_day_start()
    q = db.query(func.coalesce(func.sum(ApiUsage.quota_units), 0)).filter(
        ApiUsage.occurred_at >= since,
        ApiUsage.provider == "youtube",
    )
    if workspace_id is not None:
        q = q.filter(ApiUsage.workspace_id == workspace_id)
    return int(q.scalar() or 0)


def youtube_quota_snapshot(
    db: Session, workspace_id: str, settings: Settings | None = None
) -> dict:
    """Workspace-facing meter + shared project safety status."""
    settings = settings or get_settings()
    since = youtube_quota_day_start()
    ws_used = youtube_units_used(db, since=since, workspace_id=workspace_id)
    project_used = youtube_units_used(db, since=since, workspace_id=None)
    ws_budget = settings.workspace_youtube_daily_quota
    project_budget = settings.youtube_daily_quota
    reserve = settings.youtube_project_reserve

    ws_remaining = max(0, ws_budget - ws_used)
    project_remaining = max(0, project_budget - project_used)
    project_spendable = max(0, project_remaining - reserve)

    block_reason: QuotaBlockReason | None = None
    if ws_remaining <= 0:
        block_reason = "workspace"
    elif project_spendable <= 0:
        block_reason = "project"

    return {
        "used_units": ws_used,
        "daily_budget": ws_budget,
        "remaining_estimate": min(ws_remaining, project_spendable)
        if block_reason != "workspace"
        else 0,
        "project_used_units": project_used,
        "project_daily_budget": project_budget,
        "project_remaining_estimate": project_remaining,
        "block_reason": block_reason,
    }


def assert_can_spend_youtube_quota(
    db: Session, workspace_id: str, settings: Settings | None = None
) -> None:
    settings = settings or get_settings()
    snap = youtube_quota_snapshot(db, workspace_id, settings=settings)
    if snap["block_reason"] == "workspace":
        raise HTTPException(
            429,
            f"Workspace YouTube quota reached "
            f"({settings.workspace_youtube_daily_quota} units/day). Resets midnight Pacific.",
        )
    if snap["block_reason"] == "project":
        raise HTTPException(
            429,
            "Shared YouTube project quota is nearly exhausted for today. "
            "Resets midnight Pacific.",
        )
