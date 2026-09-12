from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.caps import (
    assert_can_add_channel,
    assert_can_enqueue_job,
    assert_can_spend_youtube_quota,
    youtube_quota_snapshot,
)
from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.auth.ownership import require_channel, require_job, require_video
from app.config import get_settings
from app.db.session import get_db
from app.ingestion.pipeline import (
    clear_settled_ingest_jobs,
    enqueue_ingest,
    list_ingest_jobs,
    list_open_jobs,
)
from app.models import (
    ApiUsage,
    Channel,
    ChannelBaseline,
    IngestionJob,
    ProviderRun,
    Transcript,
    Video,
    VideoPerformanceMetric,
)
from app.schemas import (
    AddChannelRequest,
    ChannelListItem,
    ChannelOverview,
    JobOut,
    ProviderRunOut,
    QuotaSummary,
    TranscriptChannelSummary,
    TranscriptCoverage,
    TranscriptFetchRequest,
    TranscriptJobOut,
    TranscriptOut,
    TranscriptSegmentOut,
    TranscriptUsage,
    VideoDetail,
    VideoListResponse,
    VideoRow,
)
from app.services.youtube.quota import youtube_quota_day_start
from app.transcripts.pipeline import coverage_for_channel, enqueue_for_channel, open_transcript_jobs
from app.transcripts.status import matches_transcript_filter, transcript_bucket

router = APIRouter()


def _video_bucket(t: Transcript | None, *, job_open: bool = False) -> str:
    return transcript_bucket(
        status=None if t is None else t.status,
        quality=None if t is None else t.quality_status,
        job_open=job_open,
    )


def _cost_for_channel(db: Session, channel_id: str) -> float:
    total = (
        db.query(func.coalesce(func.sum(ProviderRun.estimated_cost_usd), 0.0))
        .join(IngestionJob, ProviderRun.ingestion_job_id == IngestionJob.id)
        .filter(IngestionJob.channel_id == channel_id)
        .scalar()
    )
    return float(total or 0.0)


def _latest_job_status(db: Session, channel_id: str) -> str | None:
    job = (
        db.query(IngestionJob)
        .filter(IngestionJob.channel_id == channel_id)
        .order_by(IngestionJob.created_at.desc())
        .first()
    )
    return job.status if job else None


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/quota", response_model=QuotaSummary)
def quota(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    settings = get_settings()
    since = youtube_quota_day_start()
    used = (
        db.query(func.coalesce(func.sum(ApiUsage.quota_units), 0))
        .filter(
            ApiUsage.occurred_at >= since,
            ApiUsage.provider == "youtube",
            ApiUsage.workspace_id == ctx.workspace_id,
        )
        .scalar()
    )
    used_i = int(used or 0)
    return QuotaSummary(
        used_units=used_i,
        daily_budget=settings.youtube_daily_quota,
        remaining_estimate=max(0, settings.youtube_daily_quota - used_i),
    )


@router.post("/channels", response_model=JobOut)
def add_channel(
    body: AddChannelRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    assert_can_add_channel(db, ctx.workspace_id)
    assert_can_enqueue_job(db, ctx.workspace_id)
    job = enqueue_ingest(db, body.input, workspace_id=ctx.workspace_id)
    return job


@router.get("/jobs/open", response_model=list[TranscriptJobOut])
def open_jobs(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=50, le=200),
):
    return _job_out_enriched(db, list_open_jobs(db, limit=limit, workspace_id=ctx.workspace_id))


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    return require_job(db, ctx.workspace_id, job_id)


def _job_out_enriched(db: Session, jobs: list[IngestionJob]) -> list[TranscriptJobOut]:
    channel_ids = {j.channel_id for j in jobs if j.channel_id}
    channels = {
        c.id: c for c in db.query(Channel).filter(Channel.id.in_(channel_ids or {"__none__"})).all()
    }
    yt_ids = [j.input_ref for j in jobs if j.input_ref and j.job_type != "ingest_channel"]
    videos = {
        v.youtube_video_id: v
        for v in db.query(Video).filter(Video.youtube_video_id.in_(yt_ids or ["__none__"])).all()
    }
    items: list[TranscriptJobOut] = []
    for j in jobs:
        video = videos.get(j.input_ref or "")
        channel = channels.get(j.channel_id) if j.channel_id else None
        progress = j.progress or {}
        qs = progress.get("quality_status") if isinstance(progress, dict) else None
        items.append(
            TranscriptJobOut(
                id=j.id,
                job_type=j.job_type,
                status=j.status,
                channel_id=j.channel_id,
                input_ref=j.input_ref,
                started_at=j.started_at,
                finished_at=j.finished_at,
                error=j.error,
                attempts=j.attempts,
                item_count=j.item_count,
                skipped_count=j.skipped_count,
                progress=j.progress,
                video_title=video.title if video else None,
                youtube_video_id=video.youtube_video_id
                if video
                else (None if j.job_type == "ingest_channel" else j.input_ref),
                quality_status=qs if isinstance(qs, str) else None,
                channel_title=channel.title if channel else None,
            )
        )
    return items


@router.get("/channels/{channel_id}/ingest/jobs", response_model=list[TranscriptJobOut])
def ingest_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=40, le=200),
):
    require_channel(db, ctx.workspace_id, channel_id)
    return _job_out_enriched(db, list_ingest_jobs(db, channel_id, limit=limit))


@router.post("/channels/{channel_id}/ingest/jobs/clear")
def ingest_clear_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return {"cleared": clear_settled_ingest_jobs(db, channel.id)}


@router.get("/channels", response_model=list[ChannelListItem])
def list_channels(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channels = (
        db.query(Channel)
        .filter(Channel.archived_at.is_(None), Channel.workspace_id == ctx.workspace_id)
        .order_by(Channel.title.asc())
        .all()
    )
    counts = dict(
        db.query(Video.channel_id, func.count(Video.id)).group_by(Video.channel_id).all()
    )
    return [
        ChannelListItem(
            id=c.id,
            youtube_channel_id=c.youtube_channel_id,
            title=c.title,
            thumbnail_url=c.thumbnail_url,
            subscriber_count=c.subscriber_count,
            hidden_subscriber_count=c.hidden_subscriber_count,
            video_count=c.video_count,
            view_count=c.view_count,
            last_ingested_at=c.last_ingested_at,
            ingested_video_count=int(counts.get(c.id, 0)),
            latest_job_status=_latest_job_status(db, c.id),
        )
        for c in channels
    ]


@router.post("/channels/{channel_id}/refresh", response_model=JobOut)
def refresh_channel(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    assert_can_enqueue_job(db, ctx.workspace_id)
    job = enqueue_ingest(db, channel.youtube_channel_id, workspace_id=ctx.workspace_id)
    job.channel_id = channel.id
    db.commit()
    db.refresh(job)
    return job


@router.post("/channels/{channel_id}/archive")
def archive_channel(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    from app.ingestion.persist import now_utc

    channel = require_channel(db, ctx.workspace_id, channel_id)
    channel.archived_at = now_utc() if channel.archived_at is None else None
    db.commit()
    return {"id": channel.id, "archived": channel.archived_at is not None}


@router.delete("/channels/{channel_id}")
def delete_channel(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    from app.channels.purge import ChannelBusyError, purge_channel

    channel = require_channel(db, ctx.workspace_id, channel_id)
    try:
        purge_channel(db, channel)
    except ChannelBusyError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"id": channel_id, "deleted": True}


@router.get("/channels/{channel_id}", response_model=ChannelOverview)
def channel_overview(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    settings = get_settings()
    videos = db.query(Video).filter_by(channel_id=channel.id).all()
    longform = [v for v in videos if not v.is_short]
    shorts = [v for v in videos if v.is_short]
    baseline = (
        db.query(ChannelBaseline)
        .filter_by(
            channel_id=channel.id,
            reference_group="all_longform",
            calculation_version=settings.calculation_version,
        )
        .one_or_none()
    )
    dated = [v.published_at for v in videos if v.published_at]
    freq = None
    if len(dated) >= 2:
        span_days = max((max(dated) - min(dated)).days, 1)
        freq = (len(dated) / span_days) * 7

    cov = coverage_for_channel(db, channel.id)

    return ChannelOverview(
        id=channel.id,
        youtube_channel_id=channel.youtube_channel_id,
        title=channel.title,
        description=channel.description,
        custom_url=channel.custom_url,
        thumbnail_url=channel.thumbnail_url,
        subscriber_count=channel.subscriber_count,
        hidden_subscriber_count=channel.hidden_subscriber_count,
        video_count=channel.video_count,
        view_count=channel.view_count,
        published_at=channel.published_at,
        stats_collected_at=channel.stats_collected_at,
        last_ingested_at=channel.last_ingested_at,
        ingested_video_count=len(videos),
        longform_count=len(longform),
        shorts_count=len(shorts),
        median_views=baseline.median_views if baseline else None,
        mean_views=baseline.mean_views if baseline else None,
        stddev_views=baseline.stddev_views if baseline else None,
        mad_views=baseline.mad_views if baseline else None,
        upload_frequency_per_week=freq,
        reference_group="all_longform",
        calculation_version=baseline.calculation_version if baseline else None,
        transcript_complete=cov["complete"],
        transcript_excellent=cov["excellent"],
        transcript_good=cov["good"],
        transcript_usable=cov["usable"],
        transcript_unavailable=cov["unavailable"],
        transcript_poor=cov["poor"],
        transcript_failed=cov["failed"],
        transcript_pending=cov["pending"],
        transcript_missing=cov["missing"],
        transcript_coverage_pct=cov["coverage_pct"],
    )


@router.get("/channels/{channel_id}/videos", response_model=VideoListResponse)
def list_videos(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    q: str | None = None,
    bucket: str | None = None,
    is_short: bool | None = None,
    min_views: int | None = None,
    max_views: int | None = None,
    min_relative: float | None = None,
    max_relative: float | None = None,
    reference_group: str = Query(default="all_longform"),
    sort: str = Query(default="published_at"),
    order: str = Query(default="desc"),
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
    transcript_quality: str | None = None,
):
    require_channel(db, ctx.workspace_id, channel_id)
    settings = get_settings()
    query = db.query(Video).filter(Video.channel_id == channel_id)
    if q:
        query = query.filter(Video.title.ilike(f"%{q}%"))
    if is_short is not None:
        query = query.filter(Video.is_short == is_short)
    if min_views is not None:
        query = query.filter(Video.view_count >= min_views)
    if max_views is not None:
        query = query.filter(Video.view_count <= max_views)

    videos = query.all()
    perf_rows = (
        db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_([v.id for v in videos] or ["__none__"]),
            VideoPerformanceMetric.reference_group == reference_group,
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    )
    perf_by_video = {p.video_id: p for p in perf_rows}

    if bucket:
        videos = [v for v in videos if (perf_by_video.get(v.id) and perf_by_video[v.id].performance_bucket == bucket)]
    if min_relative is not None:
        videos = [
            v
            for v in videos
            if perf_by_video.get(v.id) and perf_by_video[v.id].relative_performance is not None
            and perf_by_video[v.id].relative_performance >= min_relative
        ]
    if max_relative is not None:
        videos = [
            v
            for v in videos
            if perf_by_video.get(v.id) and perf_by_video[v.id].relative_performance is not None
            and perf_by_video[v.id].relative_performance <= max_relative
        ]

    reverse = order != "asc"
    sort_key_map = {
        "published_at": lambda v: v.published_at or datetime.min.replace(tzinfo=timezone.utc),
        "view_count": lambda v: v.view_count or -1,
        "relative_performance": lambda v: (perf_by_video.get(v.id).relative_performance if perf_by_video.get(v.id) else None) or -1,
        "duration_seconds": lambda v: v.duration_seconds or -1,
        "title": lambda v: v.title.lower(),
    }
    key = sort_key_map.get(sort, sort_key_map["published_at"])
    videos.sort(key=key, reverse=reverse)

    in_flight = open_transcript_jobs(db, channel_id)
    transcripts: dict = {}
    if transcript_quality:
        transcripts = {
            t.video_id: t
            for t in db.query(Transcript).filter(Transcript.video_id.in_([v.id for v in videos] or ["__none__"])).all()
        }
        videos = [
            v
            for v in videos
            if matches_transcript_filter(
                _video_bucket(transcripts.get(v.id), job_open=v.youtube_video_id in in_flight),
                transcript_quality,
            )
        ]
        if transcript_quality == "pending":
            rank = {"running": 0, "retrying": 1, "pending": 2}
            videos.sort(key=lambda v: rank.get(in_flight.get(v.youtube_video_id, ""), 9))

    total = len(videos)
    page = videos[offset : offset + limit]
    if not transcript_quality:
        transcripts = {
            t.video_id: t
            for t in db.query(Transcript).filter(Transcript.video_id.in_([v.id for v in page] or ["__none__"])).all()
        }

    items = []
    for v in page:
        p = perf_by_video.get(v.id)
        t = transcripts.get(v.id)
        job_status = in_flight.get(v.youtube_video_id)
        bucket = _video_bucket(t, job_open=job_status is not None)
        items.append(
            VideoRow(
                id=v.id,
                youtube_video_id=v.youtube_video_id,
                title=v.title,
                thumbnail_url=v.thumbnail_url,
                published_at=v.published_at,
                duration_seconds=v.duration_seconds,
                is_short=v.is_short,
                view_count=v.view_count,
                like_count=v.like_count,
                comment_count=v.comment_count,
                age_in_days=v.age_in_days,
                views_per_day=v.views_per_day,
                likes_per_1000_views=v.likes_per_1000_views,
                comments_per_1000_views=v.comments_per_1000_views,
                relative_performance=p.relative_performance if p else None,
                percentile_rank=p.percentile_rank if p else None,
                performance_bucket=p.performance_bucket if p else None,
                age_bucket=p.age_bucket if p else None,
                age_bucket_relative_performance=p.age_bucket_relative_performance if p else None,
                robust_z_score=p.robust_z_score if p else None,
                subscriber_ratio=p.subscriber_ratio if p else None,
                title_contains_question=v.title_contains_question,
                title_contains_currency=v.title_contains_currency,
                content_format=v.content_format,
                transcript_status=t.status if t else None,
                transcript_quality=t.quality_status if t else None,
                transcript_coverage=t.coverage_ratio if t else None,
                transcript_bucket=bucket,
                transcript_job_status=job_status,
                transcript_word_count=t.word_count if t else None,
                transcript_quality_score=t.quality_score if t else None,
            )
        )
    return VideoListResponse(items=items, total=total, reference_group=reference_group)


@router.get("/channels/{channel_id}/transcripts/coverage", response_model=TranscriptCoverage)
def transcript_coverage(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return coverage_for_channel(db, channel.id)


@router.get("/transcripts/overview", response_model=list[TranscriptChannelSummary])
def transcripts_overview(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channels = (
        db.query(Channel)
        .filter(Channel.archived_at.is_(None), Channel.workspace_id == ctx.workspace_id)
        .order_by(Channel.title.asc())
        .all()
    )
    out: list[TranscriptChannelSummary] = []
    for c in channels:
        cov = coverage_for_channel(db, c.id)
        out.append(
            TranscriptChannelSummary(
                id=c.id,
                youtube_channel_id=c.youtube_channel_id,
                title=c.title,
                thumbnail_url=c.thumbnail_url,
                longform_count=cov["longform_count"],
                complete=cov["complete"],
                excellent=cov["excellent"],
                good=cov["good"],
                usable=cov["usable"],
                unavailable=cov["unavailable"],
                poor=cov["poor"],
                failed=cov["failed"],
                pending=cov["pending"],
                missing=cov["missing"],
                pending_jobs=cov["pending_jobs"],
                coverage_pct=cov["coverage_pct"],
                estimated_cost_usd=_cost_for_channel(db, c.id),
            )
        )
    return out


@router.get("/channels/{channel_id}/transcripts/jobs", response_model=list[TranscriptJobOut])
def transcript_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=40, le=200),
):
    require_channel(db, ctx.workspace_id, channel_id)
    jobs = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == "fetch_transcript",
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(limit)
        .all()
    )
    yt_ids = [j.input_ref for j in jobs if j.input_ref]
    videos = {
        v.youtube_video_id: v
        for v in db.query(Video).filter(Video.youtube_video_id.in_(yt_ids or ["__none__"])).all()
    }
    items: list[TranscriptJobOut] = []
    for j in jobs:
        video = videos.get(j.input_ref or "")
        progress = j.progress or {}
        qs = progress.get("quality_status") if isinstance(progress, dict) else None
        items.append(
            TranscriptJobOut(
                id=j.id,
                job_type=j.job_type,
                status=j.status,
                channel_id=j.channel_id,
                input_ref=j.input_ref,
                started_at=j.started_at,
                finished_at=j.finished_at,
                error=j.error,
                attempts=j.attempts,
                item_count=j.item_count,
                skipped_count=j.skipped_count,
                progress=j.progress,
                video_title=video.title if video else None,
                youtube_video_id=j.input_ref,
                quality_status=qs if isinstance(qs, str) else None,
            )
        )
    return items


@router.get("/channels/{channel_id}/transcripts/usage", response_model=TranscriptUsage)
def transcript_usage(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=25, le=200),
):
    require_channel(db, ctx.workspace_id, channel_id)
    runs = (
        db.query(ProviderRun)
        .join(IngestionJob, ProviderRun.ingestion_job_id == IngestionJob.id)
        .filter(IngestionJob.channel_id == channel_id)
        .order_by(ProviderRun.retrieved_at.desc())
        .all()
    )
    cost = sum(float(r.estimated_cost_usd or 0) for r in runs)
    requested = sum(r.videos_requested or 0 for r in runs)
    successful = sum(r.videos_successful or 0 for r in runs)
    failed = sum(r.videos_failed or 0 for r in runs)
    recent = runs[:limit]
    return TranscriptUsage(
        run_count=len(runs),
        videos_requested=requested,
        videos_successful=successful,
        videos_failed=failed,
        estimated_cost_usd=round(cost, 6),
        last_retrieved_at=runs[0].retrieved_at if runs else None,
        runs=[
            ProviderRunOut(
                id=r.id,
                provider=r.provider,
                actor_id=r.actor_id,
                videos_requested=r.videos_requested,
                videos_successful=r.videos_successful,
                videos_failed=r.videos_failed,
                runtime_seconds=r.runtime_seconds,
                estimated_cost_usd=r.estimated_cost_usd,
                retrieved_at=r.retrieved_at,
                provider_run_id=r.provider_run_id,
            )
            for r in recent
        ],
    )


@router.post("/channels/{channel_id}/transcripts/fetch")
def fetch_transcripts(
    channel_id: str,
    body: TranscriptFetchRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    if body.mode not in {"missing", "failed", "selected", "outliers"}:
        raise HTTPException(400, "mode must be missing, failed, selected, or outliers")
    if body.mode == "selected" and not body.video_ids:
        raise HTTPException(400, "video_ids required for selected mode")
    if body.pick not in {"latest", "oldest", "relevance"}:
        raise HTTPException(400, "pick must be latest, oldest, or relevance")
    assert_can_enqueue_job(db, ctx.workspace_id)
    jobs = enqueue_for_channel(
        db,
        channel.id,
        mode=body.mode,
        video_ids=body.video_ids,
        limit=body.limit,
        force=body.force,
        pick=body.pick,
    )
    return {"enqueued": len(jobs), "job_ids": [j.id for j in jobs]}


@router.get("/videos/{video_id}", response_model=VideoDetail)
def video_detail(
    video_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    video = require_video(db, ctx.workspace_id, video_id)
    t = db.query(Transcript).filter_by(video_id=video.id).one_or_none()
    transcript = None
    if t:
        segs = sorted(t.segments, key=lambda s: s.segment_index)
        transcript = TranscriptOut(
            id=t.id,
            video_id=t.video_id,
            provider=t.provider,
            provider_actor_id=t.provider_actor_id,
            language=t.language,
            transcript_type=t.transcript_type,
            is_auto_generated=t.is_auto_generated,
            status=t.status,
            full_text=t.full_text,
            word_count=t.word_count,
            segment_count=t.segment_count,
            retrieved_at=t.retrieved_at,
            quality_score=t.quality_score,
            quality_status=t.quality_status,
            coverage_ratio=t.coverage_ratio,
            quality_details=t.quality_details,
            parser_version=t.parser_version,
            keywords=t.keywords,
            categories=t.categories,
            segments=[
                TranscriptSegmentOut(
                    segment_index=s.segment_index,
                    start_seconds=s.start_seconds,
                    end_seconds=s.end_seconds,
                    duration_seconds=s.duration_seconds,
                    text=s.text,
                )
                for s in segs
            ],
        )
    return VideoDetail(
        id=video.id,
        youtube_video_id=video.youtube_video_id,
        channel_id=video.channel_id,
        title=video.title,
        description=video.description,
        thumbnail_url=video.thumbnail_url,
        published_at=video.published_at,
        duration_seconds=video.duration_seconds,
        is_short=video.is_short,
        content_format=video.content_format,
        view_count=video.view_count,
        like_count=video.like_count,
        comment_count=video.comment_count,
        default_language=video.default_language,
        default_audio_language=video.default_audio_language,
        transcript=transcript,
    )


@router.post("/videos/{video_id}/transcript/fetch")
def fetch_one_video_transcript(
    video_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    video = require_video(db, ctx.workspace_id, video_id)
    assert_can_enqueue_job(db, ctx.workspace_id)
    jobs = enqueue_for_channel(db, video.channel_id, mode="selected", video_ids=[video.id], force=True)
    return {"enqueued": len(jobs), "job_ids": [j.id for j in jobs]}
