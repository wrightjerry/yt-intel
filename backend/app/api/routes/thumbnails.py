from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db
from app.models import Channel, ThumbnailAsset, Video, VideoPerformanceMetric
from app.schemas import ThumbnailAcquireRequest, ThumbnailCoverage, ThumbnailVideoRow, TranscriptJobOut
from app.thumbnails.pipeline import (
    clear_settled_jobs,
    cohort15_video_ids,
    coverage_for_channel,
    current_asset,
    enqueue_for_videos,
    list_eligible_videos,
    list_fetch_jobs,
    open_jobs_by_video_id,
    ui_asset_status,
)

router = APIRouter(tags=["thumbnails"])


@router.get("/channels/{channel_id}/thumbnails/coverage", response_model=ThumbnailCoverage)
def thumbnails_coverage(channel_id: str, db: Session = Depends(get_db)):
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")
    return coverage_for_channel(db, channel.id)


@router.get("/channels/{channel_id}/thumbnails/videos", response_model=list[ThumbnailVideoRow])
def thumbnails_videos(channel_id: str, db: Session = Depends(get_db)):
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")
    settings = get_settings()
    videos = list_eligible_videos(db, channel.id)
    if not videos:
        return []
    ids = [v.id for v in videos]
    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_(ids),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(ThumbnailAsset.channel_id == channel_id, ThumbnailAsset.is_current.is_(True))
        .all()
    }
    open_jobs = open_jobs_by_video_id(db, channel_id)
    rows: list[ThumbnailVideoRow] = []
    for v in videos:
        asset = assets.get(v.id)
        # Prefer stored current asset for display fields
        stored = asset if asset and asset.status == "stored" else current_asset(db, v.id)
        p = perfs.get(v.id)
        status = ui_asset_status(asset=asset, open_job=open_jobs.get(v.id))
        rows.append(
            ThumbnailVideoRow(
                id=v.id,
                youtube_video_id=v.youtube_video_id,
                title=v.title,
                thumbnail_url=v.thumbnail_url,
                published_at=v.published_at,
                relative_performance=p.relative_performance if p else None,
                performance_bucket=p.performance_bucket if p else None,
                asset_status=status,
                asset_id=stored.id if stored else None,
                width=stored.width if stored else None,
                height=stored.height if stored else None,
                image_hash=stored.image_hash if stored else None,
                version=stored.version if stored else None,
            )
        )
    return rows


@router.get("/channels/{channel_id}/thumbnails/jobs", response_model=list[TranscriptJobOut])
def thumbnails_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    limit: int = Query(default=40, le=200),
):
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")
    jobs = list_fetch_jobs(db, channel.id, limit=limit)
    out: list[TranscriptJobOut] = []
    for job in jobs:
        vid = (job.progress or {}).get("video_id")
        video = db.get(Video, vid) if isinstance(vid, str) else None
        if video is None and job.input_ref:
            video = (
                db.query(Video)
                .filter_by(youtube_video_id=job.input_ref, channel_id=channel.id)
                .one_or_none()
            )
        out.append(
            TranscriptJobOut(
                id=job.id,
                job_type=job.job_type,
                status=job.status,
                channel_id=job.channel_id,
                input_ref=job.input_ref,
                started_at=job.started_at,
                finished_at=job.finished_at,
                error=job.error,
                attempts=job.attempts,
                item_count=job.item_count,
                skipped_count=job.skipped_count,
                progress=job.progress,
                video_title=video.title if video else None,
                youtube_video_id=video.youtube_video_id if video else job.input_ref,
                channel_title=channel.title,
            )
        )
    return out


@router.post("/channels/{channel_id}/thumbnails/jobs/clear")
def thumbnails_clear_jobs(channel_id: str, db: Session = Depends(get_db)):
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")
    return {"cleared": clear_settled_jobs(db, channel.id)}


@router.post("/channels/{channel_id}/thumbnails/acquire")
def thumbnails_acquire(channel_id: str, body: ThumbnailAcquireRequest, db: Session = Depends(get_db)):
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")
    if body.mode == "cohort15":
        video_ids = cohort15_video_ids(db, channel.id)
    elif body.mode == "selected":
        video_ids = list(body.video_ids or [])
        if not video_ids:
            raise HTTPException(400, "video_ids required for mode=selected")
    else:
        raise HTTPException(400, "mode must be selected or cohort15")
    eligible_ids = {v.id for v in list_eligible_videos(db, channel.id)}
    video_ids = [vid for vid in video_ids if vid in eligible_ids]
    jobs = enqueue_for_videos(db, channel.id, video_ids)
    return {
        "enqueued": len(jobs),
        "job_ids": [j.id for j in jobs],
        "video_ids": video_ids,
        "mode": body.mode,
    }


@router.get("/channels/{channel_id}/thumbnails/assets/{asset_id}/image")
def thumbnails_asset_image(channel_id: str, asset_id: str, db: Session = Depends(get_db)):
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(404, "Channel not found")
    asset = db.get(ThumbnailAsset, asset_id)
    if not asset or asset.channel_id != channel.id:
        raise HTTPException(404, "Asset not found")
    fmt = (asset.file_format or "jpeg").lower()
    media = {
        "jpeg": "image/jpeg",
        "jpg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "gif": "image/gif",
    }.get(fmt, "application/octet-stream")
    return Response(content=bytes(asset.image_bytes), media_type=media)
