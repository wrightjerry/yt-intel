from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job, assert_can_enqueue_thumbnail_analyze
from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.auth.ownership import require_channel, require_video
from app.config import get_settings
from app.db.session import get_db
from app.models import ThumbnailAsset, Video, VideoPerformanceMetric
from app.schemas import (
    ThumbnailAcquireRequest,
    ThumbnailAnalyzeRequest,
    ThumbnailCoverage,
    ThumbnailCohortsOut,
    ThumbnailInspectDetail,
    ThumbnailInspectListRow,
    ThumbnailVideoRow,
    TranscriptJobOut,
)
from app.thumbnails.cohorts import build_thumbnails_board
from app.thumbnails.pipeline import (
    analyze_cohort15_video_ids,
    clear_settled_jobs,
    cohort15_video_ids,
    completed_analysis_for_hash,
    coverage_for_channel,
    current_asset,
    enqueue_analyze_for_videos,
    enqueue_for_videos,
    list_eligible_videos,
    list_fetch_jobs,
    open_jobs_by_video_id,
    thumbnail_model,
    ui_asset_status,
)

router = APIRouter(tags=["thumbnails"])


def _perf_map(db: Session, video_ids: list[str]) -> dict:
    if not video_ids:
        return {}
    settings = get_settings()
    return {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_(video_ids),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }


def _json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [str(x) for x in data]


@router.get("/channels/{channel_id}/thumbnails/coverage", response_model=ThumbnailCoverage)
def thumbnails_coverage(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return coverage_for_channel(db, channel.id)


@router.get("/channels/{channel_id}/thumbnails/videos", response_model=list[ThumbnailVideoRow])
def thumbnails_videos(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    model = thumbnail_model()
    videos = list_eligible_videos(db, channel.id)
    if not videos:
        return []
    ids = [v.id for v in videos]
    perfs = _perf_map(db, ids)
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(ThumbnailAsset.channel_id == channel_id, ThumbnailAsset.is_current.is_(True))
        .all()
    }
    open_fetch = open_jobs_by_video_id(db, channel_id)
    open_analyze = open_jobs_by_video_id(db, channel_id, job_type="analyze_thumbnail")
    rows: list[ThumbnailVideoRow] = []
    for v in videos:
        asset = assets.get(v.id)
        stored = asset if asset and asset.status == "stored" else current_asset(db, v.id)
        analysis = None
        if stored:
            analysis = completed_analysis_for_hash(db, stored.image_hash, model=model)
        p = perfs.get(v.id)
        status = ui_asset_status(
            asset=asset,
            open_job=open_fetch.get(v.id),
            analysis=analysis,
            open_analyze_job=open_analyze.get(v.id),
        )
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
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=40, le=200),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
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
def thumbnails_clear_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return {"cleared": clear_settled_jobs(db, channel.id)}


@router.post("/channels/{channel_id}/thumbnails/acquire")
def thumbnails_acquire(
    channel_id: str,
    body: ThumbnailAcquireRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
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
    assert_can_enqueue_job(db, ctx.workspace_id)
    jobs = enqueue_for_videos(db, channel.id, video_ids, force=body.force)
    return {
        "enqueued": len(jobs),
        "job_ids": [j.id for j in jobs],
        "video_ids": video_ids,
        "mode": body.mode,
    }


@router.post("/channels/{channel_id}/thumbnails/analyze")
def thumbnails_analyze(
    channel_id: str,
    body: ThumbnailAnalyzeRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    settings = get_settings()
    if not settings.anthropic_api_key:
        raise HTTPException(400, "ANTHROPIC_API_KEY is not set")
    if body.mode == "cohort15":
        video_ids = analyze_cohort15_video_ids(db, channel.id)
    elif body.mode == "selected":
        video_ids = list(body.video_ids or [])
        if not video_ids:
            raise HTTPException(400, "video_ids required for mode=selected")
    else:
        raise HTTPException(400, "mode must be selected or cohort15")
    stored_ids = {
        a.video_id
        for a in db.query(ThumbnailAsset.video_id)
        .filter(
            ThumbnailAsset.channel_id == channel.id,
            ThumbnailAsset.is_current.is_(True),
            ThumbnailAsset.status == "stored",
        )
        .all()
    }
    video_ids = [vid for vid in video_ids if vid in stored_ids]
    assert_can_enqueue_thumbnail_analyze(db, ctx.workspace_id)
    jobs = enqueue_analyze_for_videos(db, channel.id, video_ids, force=body.force)
    return {
        "enqueued": len(jobs),
        "job_ids": [j.id for j in jobs],
        "video_ids": video_ids,
        "mode": body.mode,
    }


@router.get(
    "/channels/{channel_id}/thumbnails/inspect/videos",
    response_model=list[ThumbnailInspectListRow],
)
def thumbnails_inspect_videos(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    require_channel(db, ctx.workspace_id, channel_id)
    model = thumbnail_model()
    videos = list_eligible_videos(db, channel_id)
    if not videos:
        return []
    ids = [v.id for v in videos]
    perfs = _perf_map(db, ids)
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(
            ThumbnailAsset.channel_id == channel_id,
            ThumbnailAsset.is_current.is_(True),
            ThumbnailAsset.status == "stored",
        )
        .all()
    }
    open_analyze = open_jobs_by_video_id(db, channel_id, job_type="analyze_thumbnail")
    rows: list[ThumbnailInspectListRow] = []
    for v in videos:
        asset = assets.get(v.id)
        analysis = completed_analysis_for_hash(db, asset.image_hash, model=model) if asset else None
        status = ui_asset_status(
            asset=asset,
            open_job=None,
            analysis=analysis,
            open_analyze_job=open_analyze.get(v.id),
        )
        p = perfs.get(v.id)
        rows.append(
            ThumbnailInspectListRow(
                id=v.id,
                youtube_video_id=v.youtube_video_id,
                title=v.title,
                published_at=v.published_at,
                relative_performance=p.relative_performance if p else None,
                performance_bucket=p.performance_bucket if p else None,
                analysis_status=status,
                asset_id=asset.id if asset else None,
            )
        )
    return rows


@router.get("/channels/{channel_id}/thumbnails/inspect", response_model=ThumbnailInspectDetail)
def thumbnails_inspect(
    channel_id: str,
    video_id: str = Query(...),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    video = require_video(db, ctx.workspace_id, video_id)
    if video.channel_id != channel.id:
        raise HTTPException(404, "Video not found")
    model = thumbnail_model()
    asset = current_asset(db, video.id)
    analysis = completed_analysis_for_hash(db, asset.image_hash, model=model) if asset else None
    open_analyze = open_jobs_by_video_id(db, channel.id, job_type="analyze_thumbnail")
    status = ui_asset_status(
        asset=asset,
        open_job=None,
        analysis=analysis,
        open_analyze_job=open_analyze.get(video.id),
    )
    perfs = _perf_map(db, [video.id])
    p = perfs.get(video.id)
    detail = ThumbnailInspectDetail(
        video_id=video.id,
        youtube_video_id=video.youtube_video_id,
        title=video.title,
        published_at=video.published_at,
        relative_performance=p.relative_performance if p else None,
        performance_bucket=p.performance_bucket if p else None,
        analysis_status=status,
        asset_id=asset.id if asset else None,
        width=asset.width if asset else None,
        height=asset.height if asset else None,
        image_hash=asset.image_hash if asset else None,
        version=asset.version if asset else None,
    )
    if analysis and analysis.status == "completed":
        detail.visible_text = analysis.visible_text
        detail.text_density = analysis.text_density
        detail.text_word_count = analysis.text_word_count
        detail.numbers_present = analysis.numbers_present
        detail.currency_present = analysis.currency_present
        detail.percent_present = analysis.percent_present
        detail.face_present = analysis.face_present
        detail.face_count = analysis.face_count
        detail.logo_present = analysis.logo_present
        detail.brand_count = analysis.brand_count
        detail.primary_brands = _json_list(analysis.primary_brands_json)
        detail.primary_subject = analysis.primary_subject
        detail.secondary_subjects = _json_list(analysis.secondary_subjects_json)
        detail.layout = analysis.layout
        detail.split_screen = analysis.split_screen
        detail.visual_conflict = analysis.visual_conflict
        detail.primary_emotion = analysis.primary_emotion
        detail.secondary_emotions = _json_list(analysis.secondary_emotions_json)
        detail.primary_archetype = analysis.primary_archetype
        detail.secondary_archetype = analysis.secondary_archetype
        detail.title_thumb_relationship = analysis.title_thumb_relationship
        detail.confidence = analysis.confidence
        detail.evidence_notes = analysis.evidence_notes
        detail.model = analysis.model
        detail.prompt_version = analysis.prompt_version
        detail.cost_usd = analysis.cost_usd
        detail.input_tokens = analysis.input_tokens
        detail.output_tokens = analysis.output_tokens
    return detail


@router.get("/channels/{channel_id}/thumbnails/cohorts", response_model=ThumbnailCohortsOut)
def thumbnails_cohorts(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return build_thumbnails_board(db, channel.id)


@router.get("/channels/{channel_id}/thumbnails/assets/{asset_id}/image")
def thumbnails_asset_image(
    channel_id: str,
    asset_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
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
