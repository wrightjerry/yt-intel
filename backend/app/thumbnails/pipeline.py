from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import IngestionJob, ThumbnailAsset, Video, VideoPerformanceMetric
from app.thumbnails.acquire import (
    ACTIVE_JOB,
    CLEARED_JOB,
    ENQUEUE_MAX,
    JOB_TYPE,
    SETTLED_JOB,
    SOURCE,
    cdn_fallback_urls,
    image_hash,
    parse_image_meta,
    pick_cohort15,
)

log = get_logger("thumbnails.pipeline")


def existing_open_job(db: Session, youtube_video_id: str) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == JOB_TYPE,
            IngestionJob.input_ref == youtube_video_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .first()
    )


def current_asset(db: Session, video_id: str) -> ThumbnailAsset | None:
    return (
        db.query(ThumbnailAsset)
        .filter_by(video_id=video_id, is_current=True, status="stored")
        .one_or_none()
    )


def list_eligible_videos(db: Session, channel_id: str) -> list[Video]:
    return (
        db.query(Video)
        .filter(
            Video.channel_id == channel_id,
            Video.content_format == "long_form",
            Video.thumbnail_url.isnot(None),
            Video.thumbnail_url != "",
        )
        .order_by(Video.published_at.desc())
        .all()
    )


def enqueue_fetch_job(db: Session, video: Video) -> IngestionJob | None:
    if not video.thumbnail_url:
        return None
    if video.content_format != "long_form":
        return None
    if existing_open_job(db, video.youtube_video_id):
        return None
    job = IngestionJob(
        id=new_id(),
        job_type=JOB_TYPE,
        status="pending",
        channel_id=video.channel_id,
        input_ref=video.youtube_video_id,
        provider="internal",
        progress={
            "stage": "queued",
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
        },
    )
    db.add(job)
    db.flush()
    return job


def enqueue_for_videos(db: Session, channel_id: str, video_ids: list[str]) -> list[IngestionJob]:
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.id.in_(video_ids))
        .order_by(Video.published_at.desc())
        .all()
    )
    by_id = {v.id: v for v in videos}
    jobs: list[IngestionJob] = []
    for vid in video_ids:
        video = by_id.get(vid)
        if not video:
            continue
        job = enqueue_fetch_job(db, video)
        if job:
            jobs.append(job)
        if len(jobs) >= ENQUEUE_MAX:
            break
    db.commit()
    log.info("thumbnail_jobs_enqueued", channel_id=channel_id, count=len(jobs))
    return jobs


def cohort15_video_ids(db: Session, channel_id: str) -> list[str]:
    settings = get_settings()
    eligible = list_eligible_videos(db, channel_id)
    if not eligible:
        return []
    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_([v.id for v in eligible]),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    rows = [
        {
            "id": v.id,
            "performance_bucket": (perfs[v.id].performance_bucket if v.id in perfs else None),
            "relative_performance": (perfs[v.id].relative_performance if v.id in perfs else None),
        }
        for v in eligible
    ]
    return pick_cohort15(rows)


def list_fetch_jobs(db: Session, channel_id: str, *, limit: int = 40) -> list[IngestionJob]:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == JOB_TYPE,
            IngestionJob.status != CLEARED_JOB,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(limit)
        .all()
    )


def clear_settled_jobs(db: Session, channel_id: str) -> int:
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == JOB_TYPE,
            IngestionJob.status.in_(SETTLED_JOB),
        )
        .all()
    )
    for job in rows:
        job.status = CLEARED_JOB
    db.commit()
    log.info("thumbnail_jobs_cleared", channel_id=channel_id, count=len(rows))
    return len(rows)


def open_jobs_by_video_id(db: Session, channel_id: str) -> dict[str, IngestionJob]:
    jobs = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == JOB_TYPE,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .all()
    )
    out: dict[str, IngestionJob] = {}
    for job in jobs:
        vid = (job.progress or {}).get("video_id")
        if isinstance(vid, str) and vid:
            out[vid] = job
    return out


def ui_asset_status(
    *,
    asset: ThumbnailAsset | None,
    open_job: IngestionJob | None,
) -> str:
    if open_job:
        return open_job.status if open_job.status in ACTIVE_JOB else "pending"
    if asset and asset.status == "stored":
        return "stored"
    if asset and asset.status in {"failed", "unavailable"}:
        return asset.status
    return "missing"


def coverage_for_channel(db: Session, channel_id: str) -> dict[str, Any]:
    eligible = list_eligible_videos(db, channel_id)
    eligible_ids = [v.id for v in eligible]
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(
            ThumbnailAsset.channel_id == channel_id,
            ThumbnailAsset.is_current.is_(True),
        )
        .all()
    }
    stored = 0
    failed = 0
    unavailable = 0
    for vid in eligible_ids:
        a = assets.get(vid)
        if not a:
            continue
        if a.status == "stored":
            stored += 1
        elif a.status == "failed":
            failed += 1
        elif a.status == "unavailable":
            unavailable += 1
    pending = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == JOB_TYPE,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .count()
    )
    missing = len(eligible_ids) - stored
    if missing < 0:
        missing = 0
    return {
        "eligible": len(eligible),
        "stored": stored,
        "missing": missing,
        "failed": failed,
        "unavailable": unavailable,
        "pending": pending,
    }


def _try_download(client: httpx.Client, url: str) -> tuple[bytes, str] | None:
    try:
        resp = client.get(url, follow_redirects=True, timeout=30.0)
    except httpx.HTTPError:
        return None
    if resp.status_code != 200 or not resp.content:
        return None
    ctype = (resp.headers.get("content-type") or "").lower()
    body = bytes(resp.content)
    if ctype.startswith("image/") or _looks_like_image(body):
        try:
            parse_image_meta(body)
        except ValueError:
            return None
        return body, url
    return None


def _looks_like_image(data: bytes) -> bool:
    if len(data) < 4:
        return False
    if data[:3] == b"\xff\xd8\xff":
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def fetch_one(
    db: Session,
    job: IngestionJob,
    *,
    client: httpx.Client | None = None,
    settings: Settings | None = None,
) -> None:
    _ = settings or get_settings()
    video = (
        db.query(Video)
        .filter_by(youtube_video_id=job.input_ref, channel_id=job.channel_id)
        .one_or_none()
    )
    if not video:
        job.status = "failed"
        job.error = "Video not found"
        db.commit()
        return

    progress = dict(job.progress or {})
    progress["stage"] = "fetching"
    progress["video_id"] = video.id
    job.progress = progress
    db.commit()

    urls = cdn_fallback_urls(video.youtube_video_id, video.thumbnail_url)
    own_client = client is None
    http = client or httpx.Client()
    try:
        downloaded: tuple[bytes, str] | None = None
        for url in urls:
            downloaded = _try_download(http, url)
            if downloaded:
                break
        if not downloaded:
            job.status = "failed"
            job.error = "Thumbnail unavailable after CDN fallbacks"
            progress = dict(job.progress or {})
            progress["stage"] = "unavailable"
            job.progress = progress
            db.commit()
            return

        body, used_url = downloaded
        dig = image_hash(body)
        width, height, fmt = parse_image_meta(body)
        existing = current_asset(db, video.id)
        if existing and existing.image_hash == dig:
            progress = dict(job.progress or {})
            progress["stage"] = "skipped"
            progress["skipped_count"] = 1
            progress["asset_id"] = existing.id
            job.progress = progress
            job.status = "completed"
            job.error = None
            db.commit()
            log.info("thumbnail_fetch_skipped", video_id=video.id, hash=dig[:12])
            return

        prior = (
            db.query(ThumbnailAsset)
            .filter_by(video_id=video.id, is_current=True)
            .one_or_none()
        )
        next_version = 1
        if prior:
            next_version = int(prior.version or 1) + 1
            prior.is_current = False

        asset = ThumbnailAsset(
            id=new_id(),
            video_id=video.id,
            channel_id=video.channel_id,
            source_url=used_url,
            image_bytes=body,
            width=width,
            height=height,
            file_format=fmt,
            file_size=len(body),
            image_hash=dig,
            retrieved_at=now_utc(),
            source=SOURCE,
            status="stored",
            error=None,
            is_current=True,
            version=next_version,
            created_at=now_utc(),
        )
        db.add(asset)
        progress = dict(job.progress or {})
        progress["stage"] = "stored"
        progress["asset_id"] = asset.id
        progress["image_hash"] = dig
        progress["version"] = next_version
        job.progress = progress
        job.status = "completed"
        job.error = None
        db.commit()
        log.info(
            "thumbnail_stored",
            video_id=video.id,
            asset_id=asset.id,
            version=next_version,
            bytes=len(body),
        )
    finally:
        if own_client:
            http.close()
