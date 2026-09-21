from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.persist import new_id, now_utc, record_raw, record_usage
from app.logging import get_logger
from app.models import IngestionJob, ProviderRun, Transcript, TranscriptSegment, Video, VideoPerformanceMetric
from app.transcripts.apify import ApifyTranscriptError, ApifyTranscriptProvider, looks_unavailable
from app.transcripts.cleanup import clean_segments
from app.transcripts.dedup import should_fetch_transcript
from app.transcripts.normalize import normalize_transcript
from app.transcripts.enqueue import sort_videos_for_fetch
from app.transcripts.provider import TranscriptProvider
from app.transcripts.quality import score_transcript
from app.transcripts.status import ACTIVE_JOB, GOOD_QUALITY, transcript_bucket
from app.transcripts.types import PARSER_VERSION

log = get_logger("transcripts.pipeline")

OUTLIER_BUCKETS = {"major_outlier", "breakout", "strong"}
SETTLED_JOB = {"completed", "failed"}
CLEARED_JOB = "cleared"
TRANSCRIPT_JOB_TYPE = "fetch_transcript"


def _provider(settings=None) -> TranscriptProvider:
    return ApifyTranscriptProvider(settings=settings or get_settings())


def clear_settled_transcript_jobs(db: Session, channel_id: str) -> int:
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == TRANSCRIPT_JOB_TYPE,
            IngestionJob.status.in_(SETTLED_JOB),
        )
        .all()
    )
    for job in rows:
        job.status = CLEARED_JOB
    db.commit()
    log.info("transcript_jobs_cleared", channel_id=channel_id, count=len(rows))
    return len(rows)


def existing_open_job(db: Session, youtube_video_id: str) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == "fetch_transcript",
            IngestionJob.input_ref == youtube_video_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .first()
    )



def _ws_for_video(db: Session, video: Video) -> str:
    from app.models import Channel
    ch = db.get(Channel, video.channel_id)
    if not ch:
        raise ValueError(f"channel missing for video {video.id}")
    return ch.workspace_id

def enqueue_transcript_job(
    db: Session,
    video: Video,
    *,
    force: bool = False,
) -> IngestionJob | None:
    settings = get_settings()
    transcript = db.query(Transcript).filter_by(video_id=video.id).one_or_none()
    if not should_fetch_transcript(
        existing_quality=transcript.quality_status if transcript else None,
        existing_status=transcript.status if transcript else None,
        force=force,
        stored_parser_version=transcript.parser_version if transcript else None,
        current_parser_version=settings.transcript_parser_version,
    ):
        return None
    if existing_open_job(db, video.youtube_video_id):
        return None
    job = IngestionJob(
        id=new_id(),
        job_type="fetch_transcript",
        status="pending",
        channel_id=video.channel_id,
        workspace_id=_ws_for_video(db, video),
        input_ref=video.youtube_video_id,
        provider="apify",
        progress={
            "stage": "queued",
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
            "force": force,
        },
    )
    db.add(job)
    db.flush()
    return job


def enqueue_for_channel(
    db: Session,
    channel_id: str,
    *,
    mode: str = "missing",
    video_ids: list[str] | None = None,
    limit: int | None = None,
    force: bool = False,
    pick: str = "latest",
) -> list[IngestionJob]:
    if mode == "missing" and limit is None:
        limit = 50
    settings = get_settings()
    query = db.query(Video).filter(Video.channel_id == channel_id)
    if mode == "selected" and video_ids:
        query = query.filter(Video.id.in_(video_ids))
    else:
        query = query.filter(Video.content_format == "long_form")

    videos = query.all()
    perfs = (
        db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_([v.id for v in videos] or ["__none__"]),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    )
    relative_by_id = {p.video_id: p.relative_performance for p in perfs}
    buckets = {p.video_id: p.performance_bucket for p in perfs}
    if mode == "outliers":
        videos = [v for v in videos if buckets.get(v.id) in OUTLIER_BUCKETS]

    if mode != "selected":
        videos = sort_videos_for_fetch(videos, pick=pick, relative_by_id=relative_by_id)

    transcripts = {
        t.video_id: t
        for t in db.query(Transcript).filter(Transcript.video_id.in_([v.id for v in videos] or ["__none__"])).all()
    }

    jobs: list[IngestionJob] = []
    for video in videos:
        t = transcripts.get(video.id)
        if mode == "failed":
            if not t or t.status not in {"failed", "retrying"}:
                continue
            force_this = True
        elif mode == "missing":
            force_this = False
            if t and t.quality_status in GOOD_QUALITY:
                continue
        elif mode == "selected":
            force_this = force
            if not force_this and t and t.quality_status in GOOD_QUALITY:
                continue
        elif mode == "outliers":
            force_this = force
            if not force_this and t and t.quality_status in GOOD_QUALITY:
                continue
        else:
            force_this = force
            if not force_this and t and t.quality_status in GOOD_QUALITY:
                continue

        job = enqueue_transcript_job(db, video, force=force_this)
        if job:
            jobs.append(job)
        if limit is not None and len(jobs) >= limit:
            break
    db.commit()
    return jobs


def enqueue_after_ingest(db: Session, channel_id: str) -> int:
    settings = get_settings()
    if not settings.apify_auto_fetch_after_ingest:
        return 0
    if not settings.apify_api_token or not settings.apify_transcript_actor_id:
        log.info("transcript_auto_enqueue_skipped", reason="missing_apify_config")
        return 0
    jobs = enqueue_for_channel(db, channel_id, mode="missing", limit=settings.apify_auto_fetch_max)
    log.info("transcript_jobs_enqueued", channel_id=channel_id, count=len(jobs))
    return len(jobs)


def _upsert_transcript(db: Session, video: Video) -> Transcript:
    row = db.query(Transcript).filter_by(video_id=video.id).one_or_none()
    if row is None:
        row = Transcript(id=new_id(), video_id=video.id)
        db.add(row)
        db.flush()
    return row


def _replace_segments(db: Session, transcript: Transcript, segments) -> None:
    db.query(TranscriptSegment).filter_by(transcript_id=transcript.id).delete()
    for i, seg in enumerate(segments):
        db.add(
            TranscriptSegment(
                id=new_id(),
                transcript_id=transcript.id,
                segment_index=i,
                start_seconds=seg.start_seconds,
                end_seconds=seg.end_seconds,
                duration_seconds=seg.duration_seconds,
                text=seg.text,
            )
        )


def fetch_one(db: Session, job: IngestionJob, provider: TranscriptProvider | None = None) -> IngestionJob:
    settings = get_settings()
    progress = dict(job.progress or {})
    job.status = "running"
    if job.started_at is None:
        job.started_at = now_utc()
    job.attempts = (job.attempts or 0) + 1
    job.error = None
    db.commit()

    video: Video | None = None
    if progress.get("video_id"):
        video = db.get(Video, progress["video_id"])
    if video is None and job.input_ref:
        video = db.query(Video).filter_by(youtube_video_id=job.input_ref).one_or_none()
    if video is None:
        job.status = "failed"
        job.error = "Video not found for transcript job"
        job.finished_at = now_utc()
        db.commit()
        return job

    force = bool(progress.get("force"))
    existing = db.query(Transcript).filter_by(video_id=video.id).one_or_none()
    if not should_fetch_transcript(
        existing_quality=existing.quality_status if existing else None,
        existing_status=existing.status if existing else None,
        force=force,
    ):
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        job.progress = {**progress, "stage": "skipped", "reason": "already_have_good_transcript"}
        db.commit()
        return job

    provider = provider or _provider(settings)
    try:
        result = provider.get_transcript(video.youtube_video_id)
    except ApifyTranscriptError as exc:
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        db.commit()
        return job
    except Exception as exc:
        log.exception("transcript_provider_error", job_id=job.id)
        job.status = "failed"
        job.error = f"Provider error: {exc}"
        job.finished_at = now_utc()
        db.commit()
        return job

    item = result.items[0] if result.items else {"success": False, "error_message": "Empty dataset"}
    record_raw(
        db,
        job_id=job.id,
        endpoint="apify.transcript",
        payload=item,
        item_id=video.youtube_video_id,
        settings=settings,
        provider="apify",
    )
    db.add(
        ProviderRun(
            id=new_id(),
            provider="apify",
            actor_id=settings.apify_transcript_actor_id or None,
            videos_requested=result.videos_requested,
            videos_successful=result.videos_successful,
            videos_failed=result.videos_failed,
            runtime_seconds=result.runtime_seconds,
            estimated_cost_usd=result.estimated_cost_usd,
            retrieved_at=now_utc(),
            provider_run_id=result.run_id,
            ingestion_job_id=job.id,
            extra=result.extra or None,
        )
    )
    record_usage(
        db,
        job_id=job.id,
        endpoint="apify.transcript",
        quota_units=0,
        ok=result.videos_successful > 0,
        status_code=None,
        error=None if result.videos_successful else (item.get("error_message") or "transcript fetch failed"),
    )

    normalized = normalize_transcript(item)
    cleaned = clean_segments(normalized.segments)
    expected_lang = video.default_audio_language or video.default_language or "en"
    quality = score_transcript(
        cleaned,
        video_duration_seconds=video.duration_seconds,
        expected_language=expected_lang,
    )

    row = _upsert_transcript(db, video)
    row.provider = "apify"
    row.provider_actor_id = settings.apify_transcript_actor_id or None
    row.language = normalized.language
    row.transcript_type = normalized.transcript_type
    row.is_auto_generated = normalized.is_auto_generated
    row.full_text = " ".join(s.text for s in cleaned) if cleaned else None
    row.word_count = quality.word_count
    row.segment_count = quality.segment_count
    row.retrieved_at = now_utc()
    row.quality_score = quality.score
    row.quality_status = quality.status
    row.coverage_ratio = quality.coverage_ratio
    row.quality_details = quality.details
    row.raw_payload = item
    row.keywords = normalized.keywords
    row.categories = normalized.categories
    row.parser_version = PARSER_VERSION
    row.ingestion_job_id = job.id
    _replace_segments(db, row, cleaned)

    unavailable = looks_unavailable(item) or (quality.status == "unavailable" and not cleaned)
    if unavailable:
        row.status = "unavailable"
        job.status = "unavailable"
        job.error = normalized.error_message or item.get("error_message") or "Transcript unavailable"
    elif not cleaned:
        row.status = "failed"
        job.status = "failed"
        job.error = normalized.error_message or "No timed segments in provider payload"
    else:
        row.status = "completed"
        job.status = "completed"
        job.error = None
        job.item_count = 1

    job.finished_at = now_utc()
    job.progress = {
        **progress,
        "stage": "done",
        "quality_status": row.quality_status,
        "word_count": row.word_count,
        "coverage_ratio": row.coverage_ratio,
    }
    db.commit()
    log.info(
        "transcript_job_finished",
        job_id=job.id,
        video_id=video.youtube_video_id,
        status=job.status,
        quality=row.quality_status,
    )
    return job


def open_transcript_jobs(db: Session, channel_id: str) -> dict[str, str]:
    """youtube_video_id → pending|running|retrying for open fetch_transcript jobs."""
    rows = (
        db.query(IngestionJob.input_ref, IngestionJob.status)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == "fetch_transcript",
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .all()
    )
    return {ref: status for ref, status in rows if ref}


def coverage_for_channel(db: Session, channel_id: str) -> dict:
    videos = db.query(Video).filter_by(channel_id=channel_id).all()
    longform = [v for v in videos if v.content_format == "long_form"]
    ids = [v.id for v in longform]
    transcripts = {
        t.video_id: t
        for t in db.query(Transcript).filter(Transcript.video_id.in_(ids or ["__none__"])).all()
    }
    pending_jobs = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == "fetch_transcript",
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .count()
    )
    in_flight = open_transcript_jobs(db, channel_id)
    counts = {
        "missing": 0,
        "pending": 0,
        "excellent": 0,
        "good": 0,
        "usable": 0,
        "poor": 0,
        "failed": 0,
        "unavailable": 0,
    }
    for v in longform:
        t = transcripts.get(v.id)
        bucket = transcript_bucket(
            status=None if t is None else t.status,
            quality=None if t is None else t.quality_status,
            job_open=v.youtube_video_id in in_flight,
        )
        counts[bucket] = counts.get(bucket, 0) + 1
    complete = counts["excellent"] + counts["good"] + counts["usable"]
    analyzable = len(longform) or 1
    return {
        "video_count": len(videos),
        "longform_count": len(longform),
        "complete": complete,
        "excellent": counts["excellent"],
        "good": counts["good"],
        "usable": counts["usable"],
        "unavailable": counts["unavailable"],
        "poor": counts["poor"],
        "failed": counts["failed"],
        "pending": counts["pending"],
        "missing": counts["missing"],
        "pending_jobs": pending_jobs,
        "coverage_pct": round(100.0 * complete / analyzable, 1) if longform else 0.0,
    }
