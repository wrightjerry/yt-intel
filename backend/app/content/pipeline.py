from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.comments.claude import ClaudeClient, ClaudeCompleter
from app.comments.classify_pipeline import estimate_cost_usd
from app.config import Settings, get_settings
from app.content.analysis import (
    ACTIVE_JOB,
    ANALYSIS_VERSION,
    CLEARED_JOB,
    ENQUEUE_MAX,
    JOB_TYPE,
    PROMPT_VERSION as SPINE_PROMPT_VERSION,
    SETTLED_JOB,
    chunk_segments,
    is_eligible_transcript,
    pick_cohort15,
    source_hash,
)
from app.content.structure import (
    STRUCTURE_PROMPT_VERSION,
    build_extract_prompt,
    normalize_structure,
    parse_structure_response,
)
from app.ingestion.persist import new_id, now_utc, record_raw
from app.logging import get_logger
from app.models import (
    ContentAnalysisChunk,
    ContentAnalysisRun,
    ContentStructureSection,
    ContentStructureSummary,
    IngestionJob,
    ProviderRun,
    Transcript,
    TranscriptSegment,
    Video,
    VideoPerformanceMetric,
)

log = get_logger("content.pipeline")


def framework_model(settings: Settings | None = None) -> str:
    s = settings or get_settings()
    return (s.anthropic_framework_model or s.anthropic_model or "").strip()


def extract_digest(full_text: str | None, *, model: str) -> str:
    return source_hash(
        full_text=full_text,
        analysis_version=ANALYSIS_VERSION,
        prompt_version=STRUCTURE_PROMPT_VERSION,
        model=model,
    )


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


def video_for_analyze_job(db: Session, job: IngestionJob) -> Video | None:
    """Resolve the video this analyze job was enqueued for.

    youtube_video_id is unique per channel, not globally — the same YouTube id
    can exist in two workspaces. Thumbnails already scopes this way.
    """
    raw = (job.progress or {}).get("video_id")
    if isinstance(raw, str) and raw:
        found = db.get(Video, raw)
        if found is not None:
            return found
    q = db.query(Video).filter_by(youtube_video_id=job.input_ref)
    if job.channel_id:
        q = q.filter_by(channel_id=job.channel_id)
    return q.one_or_none()


def current_run(db: Session, video_id: str) -> ContentAnalysisRun | None:
    return (
        db.query(ContentAnalysisRun)
        .filter_by(video_id=video_id, analysis_version=ANALYSIS_VERSION)
        .one_or_none()
    )


def structure_summary_for_run(
    db: Session,
    run: ContentAnalysisRun | None,
    *,
    model: str | None = None,
) -> ContentStructureSummary | None:
    if not run:
        return None
    q = db.query(ContentStructureSummary).filter_by(
        run_id=run.id,
        prompt_version=STRUCTURE_PROMPT_VERSION,
    )
    if model is not None:
        q = q.filter_by(model=model)
    return q.one_or_none()


def is_structured(db: Session, run: ContentAnalysisRun | None, *, model: str | None = None) -> bool:
    if not run or run.status != "completed":
        return False
    return structure_summary_for_run(db, run, model=model) is not None


def list_eligible_videos(db: Session, channel_id: str) -> list[Video]:
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.content_format == "long_form")
        .order_by(Video.published_at.desc())
        .all()
    )
    if not videos:
        return []
    transcripts = {
        t.video_id: t
        for t in db.query(Transcript).filter(Transcript.video_id.in_([v.id for v in videos])).all()
    }
    out: list[Video] = []
    for v in videos:
        t = transcripts.get(v.id)
        if t and is_eligible_transcript(t.quality_status):
            out.append(v)
    return out



def _ws_for_video(db: Session, video: Video) -> str:
    from app.models import Channel
    ch = db.get(Channel, video.channel_id)
    if not ch:
        raise ValueError(f"channel missing for video {video.id}")
    return ch.workspace_id

def enqueue_analyze_job(
    db: Session,
    video: Video,
    *,
    force: bool = False,
    work: str = "structure",
) -> IngestionJob | None:
    """Enqueue analyze job. work: 'chunks' (spine only) | 'structure' (LLM extract)."""
    settings = get_settings()
    model = framework_model(settings)
    work = "chunks" if work == "chunks" else "structure"
    transcript = db.query(Transcript).filter_by(video_id=video.id).one_or_none()
    if not transcript or not is_eligible_transcript(transcript.quality_status):
        return None
    if existing_open_job(db, video.youtube_video_id):
        return None
    run = current_run(db, video.id)
    if not force:
        if work == "chunks":
            if run and run.status == "completed" and int(run.chunk_count or 0) > 0:
                return None
        else:
            digest = extract_digest(transcript.full_text, model=model)
            if (
                run
                and run.status == "completed"
                and run.source_hash == digest
                and is_structured(db, run, model=model)
            ):
                return None
    job = IngestionJob(
        id=new_id(),
        job_type=JOB_TYPE,
        status="pending",
        channel_id=video.channel_id,
        workspace_id=_ws_for_video(db, video),
        input_ref=video.youtube_video_id,
        provider="internal" if work == "chunks" else "anthropic",
        progress={
            "stage": "queued",
            "work": work,
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
            "force": force,
            "analysis_version": ANALYSIS_VERSION,
            "prompt_version": SPINE_PROMPT_VERSION if work == "chunks" else STRUCTURE_PROMPT_VERSION,
            "model": "" if work == "chunks" else model,
        },
    )
    db.add(job)
    db.flush()
    return job


def enqueue_for_videos(
    db: Session,
    channel_id: str,
    video_ids: list[str],
    *,
    force: bool = False,
    work: str = "structure",
) -> list[IngestionJob]:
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
        job = enqueue_analyze_job(db, video, force=force, work=work)
        if job:
            jobs.append(job)
        if len(jobs) >= ENQUEUE_MAX:
            break
    db.commit()
    log.info("analyze_jobs_enqueued", channel_id=channel_id, count=len(jobs), work=work)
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


def list_analyze_jobs(db: Session, channel_id: str, *, limit: int = 40) -> list[IngestionJob]:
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


def clear_settled_analyze_jobs(db: Session, channel_id: str) -> int:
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
    log.info("analyze_jobs_cleared", channel_id=channel_id, count=len(rows))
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


def ui_analysis_status(
    db: Session,
    *,
    video_id: str,
    run: ContentAnalysisRun | None,
    open_job: IngestionJob | None,
    model: str,
) -> str:
    if open_job:
        return open_job.status if open_job.status in ACTIVE_JOB else "pending"
    if run and run.status == "failed":
        return "failed"
    if is_structured(db, run, model=model):
        return "structured"
    if run and run.status == "completed":
        return "chunks_ready"
    return "missing"


def coverage_for_channel(db: Session, channel_id: str) -> dict:
    settings = get_settings()
    model = framework_model(settings)
    eligible = list_eligible_videos(db, channel_id)
    eligible_ids = [v.id for v in eligible]
    runs = {
        r.video_id: r
        for r in db.query(ContentAnalysisRun)
        .filter(
            ContentAnalysisRun.channel_id == channel_id,
            ContentAnalysisRun.analysis_version == ANALYSIS_VERSION,
        )
        .all()
    }
    structured = 0
    chunks_ready = 0
    failed = 0
    total_cost_usd = 0.0
    for vid in eligible_ids:
        run = runs.get(vid)
        if run and run.status == "failed":
            failed += 1
        if is_structured(db, run, model=model):
            structured += 1
            if run and run.cost_usd is not None:
                total_cost_usd += float(run.cost_usd)
        elif run and run.status == "completed":
            chunks_ready += 1
    pending = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == JOB_TYPE,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .count()
    )
    missing = len(eligible_ids) - structured - chunks_ready
    if missing < 0:
        missing = 0
    return {
        "eligible": len(eligible),
        "analyzed": structured,
        "chunks_ready": chunks_ready,
        "missing": missing,
        "pending": pending,
        "failed": failed,
        "total_cost_usd": round(total_cost_usd, 6),
        "analysis_version": ANALYSIS_VERSION,
        "prompt_version": STRUCTURE_PROMPT_VERSION,
    }


def _replace_structure(
    db: Session,
    *,
    run: ContentAnalysisRun,
    video: Video,
    normalized: dict[str, Any],
    model: str,
    raw_text: str,
) -> None:
    db.query(ContentStructureSection).filter_by(run_id=run.id).delete(synchronize_session=False)
    existing = db.query(ContentStructureSummary).filter_by(run_id=run.id).one_or_none()
    timing = normalized.get("timing") or {}
    if existing is None:
        existing = ContentStructureSummary(
            id=new_id(),
            run_id=run.id,
            video_id=video.id,
            channel_id=video.channel_id,
            archetype=normalized["archetype"],
            archetype_rationale=normalized.get("archetype_rationale") or "",
            prompt_version=STRUCTURE_PROMPT_VERSION,
            model=model,
        )
        db.add(existing)
    else:
        existing.archetype = normalized["archetype"]
        existing.archetype_rationale = normalized.get("archetype_rationale") or ""
        existing.prompt_version = STRUCTURE_PROMPT_VERSION
        existing.model = model
    existing.first_stake_start = timing.get("first_stake_start")
    existing.first_stake_end = timing.get("first_stake_end")
    existing.conflict_peak_start = timing.get("conflict_peak_start")
    existing.conflict_peak_end = timing.get("conflict_peak_end")
    existing.reveal_start = timing.get("reveal_start")
    existing.reveal_end = timing.get("reveal_end")
    existing.raw_json = raw_text[:100_000]
    for idx, sec in enumerate(normalized.get("sections") or []):
        db.add(
            ContentStructureSection(
                id=new_id(),
                run_id=run.id,
                section_index=idx,
                role=sec["role"],
                start_seconds=sec["start_seconds"],
                end_seconds=sec["end_seconds"],
                pct_duration=sec.get("pct_duration"),
                function_text=sec.get("function_text") or "",
                devices_json=json.dumps(sec.get("devices") or []),
                evidence_quote=sec.get("evidence_quote") or "",
                evidence_start=sec.get("evidence_start"),
                evidence_end=sec.get("evidence_end"),
                created_at=now_utc(),
            )
        )


def analyze_one(db: Session, job: IngestionJob, client: ClaudeCompleter | None = None) -> None:
    settings = get_settings()
    model = framework_model(settings)
    work = str((job.progress or {}).get("work") or "structure")
    if work not in {"chunks", "structure"}:
        work = "structure"
    started = now_utc()
    job.started_at = job.started_at or started
    job.attempts = int(job.attempts or 0) + 1
    job.progress = {**(job.progress or {}), "stage": "loading", "work": work}
    db.commit()

    try:
        video = video_for_analyze_job(db, job)
        if not video:
            job.status = "failed"
            job.error = "Video not found"
            job.finished_at = now_utc()
            db.commit()
            return

        transcript = db.query(Transcript).filter_by(video_id=video.id).one_or_none()
        if not transcript or not is_eligible_transcript(transcript.quality_status):
            job.status = "failed"
            job.error = "Transcript missing or not eligible"
            job.finished_at = now_utc()
            db.commit()
            return

        force = bool((job.progress or {}).get("force"))
        run = current_run(db, video.id)

        if work == "chunks":
            spine_digest = source_hash(
                full_text=transcript.full_text,
                analysis_version=ANALYSIS_VERSION,
                prompt_version=SPINE_PROMPT_VERSION,
                model="",
            )
            if not force and run and run.status == "completed" and int(run.chunk_count or 0) > 0:
                job.status = "completed"
                job.skipped_count = 1
                job.item_count = run.chunk_count or 0
                job.finished_at = now_utc()
                job.progress = {
                    **(job.progress or {}),
                    "stage": "skipped_chunks",
                    "work": "chunks",
                    "chunks": run.chunk_count,
                    "video_id": video.id,
                }
                db.commit()
                return

            job.progress = {**(job.progress or {}), "stage": "chunking", "work": "chunks", "video_id": video.id}
            db.commit()
            segments = (
                db.query(TranscriptSegment)
                .filter_by(transcript_id=transcript.id)
                .order_by(TranscriptSegment.segment_index.asc())
                .all()
            )
            chunks = chunk_segments(segments)
            already_structured = is_structured(db, run, model=model)
            if run is None:
                run = ContentAnalysisRun(
                    id=new_id(),
                    video_id=video.id,
                    channel_id=video.channel_id,
                    analysis_version=ANALYSIS_VERSION,
                    prompt_version=SPINE_PROMPT_VERSION,
                    model="",
                    source_hash=spine_digest,
                    status="running",
                )
                db.add(run)
                db.flush()
            else:
                db.query(ContentAnalysisChunk).filter_by(run_id=run.id).delete(synchronize_session=False)

            run.transcript_id = transcript.id
            run.status = "completed"
            if not already_structured:
                run.prompt_version = SPINE_PROMPT_VERSION
                run.model = ""
                run.source_hash = spine_digest
                run.cost_usd = 0.0
                run.input_tokens = None
                run.output_tokens = None
            run.word_count = transcript.word_count
            run.duration_seconds = video.duration_seconds
            run.chunk_count = len(chunks)
            run.error = None
            run.started_at = started
            run.finished_at = now_utc()
            run.ingestion_job_id = job.id
            for ch in chunks:
                db.add(
                    ContentAnalysisChunk(
                        id=new_id(),
                        run_id=run.id,
                        chunk_index=ch["chunk_index"],
                        start_seconds=ch["start_seconds"],
                        end_seconds=ch["end_seconds"],
                        text_hash=ch["text_hash"],
                        token_estimate=ch["token_estimate"],
                        text=ch["text"],
                    )
                )
            job.status = "completed"
            job.item_count = len(chunks)
            job.skipped_count = 0
            job.error = None
            job.finished_at = now_utc()
            job.progress = {
                **(job.progress or {}),
                "stage": "done",
                "work": "chunks",
                "chunks": len(chunks),
                "video_id": video.id,
                "run_id": run.id,
            }
            db.commit()
            log.info("analyze_chunks_finished", job_id=job.id, video_id=video.youtube_video_id, chunks=len(chunks))
            return

        digest = extract_digest(transcript.full_text, model=model)
        if (
            not force
            and run
            and run.status == "completed"
            and run.source_hash == digest
            and is_structured(db, run, model=model)
        ):
            job.status = "completed"
            job.skipped_count = 1
            job.item_count = run.chunk_count or 0
            job.finished_at = now_utc()
            job.progress = {
                **(job.progress or {}),
                "stage": "skipped_hash",
                "work": "structure",
                "chunks": run.chunk_count,
                "video_id": video.id,
            }
            db.commit()
            log.info("analyze_job_skipped", job_id=job.id, video_id=video.youtube_video_id)
            return

        job.progress = {**(job.progress or {}), "stage": "chunking", "work": "structure", "video_id": video.id}
        db.commit()

        segments = (
            db.query(TranscriptSegment)
            .filter_by(transcript_id=transcript.id)
            .order_by(TranscriptSegment.segment_index.asc())
            .all()
        )
        chunks = chunk_segments(segments)

        if run is None:
            run = ContentAnalysisRun(
                id=new_id(),
                video_id=video.id,
                channel_id=video.channel_id,
                analysis_version=ANALYSIS_VERSION,
                prompt_version=STRUCTURE_PROMPT_VERSION,
                model=model,
                source_hash=digest,
                status="running",
            )
            db.add(run)
            db.flush()
        else:
            db.query(ContentAnalysisChunk).filter_by(run_id=run.id).delete(synchronize_session=False)
            db.query(ContentStructureSection).filter_by(run_id=run.id).delete(synchronize_session=False)

        run.transcript_id = transcript.id
        run.status = "running"
        run.prompt_version = STRUCTURE_PROMPT_VERSION
        run.model = model
        run.source_hash = digest
        run.word_count = transcript.word_count
        run.duration_seconds = video.duration_seconds
        run.chunk_count = len(chunks)
        run.error = None
        run.started_at = started
        run.ingestion_job_id = job.id

        for ch in chunks:
            db.add(
                ContentAnalysisChunk(
                    id=new_id(),
                    run_id=run.id,
                    chunk_index=ch["chunk_index"],
                    start_seconds=ch["start_seconds"],
                    end_seconds=ch["end_seconds"],
                    text_hash=ch["text_hash"],
                    token_estimate=ch["token_estimate"],
                    text=ch["text"],
                )
            )
        db.flush()

        job.progress = {**(job.progress or {}), "stage": "extracting", "chunks": len(chunks)}
        db.commit()

        claude = client or ClaudeClient()
        owns_client = client is None
        try:
            system, user = build_extract_prompt(
                [
                    {
                        "index": c["chunk_index"],
                        "start_seconds": c["start_seconds"],
                        "end_seconds": c["end_seconds"],
                        "text": c["text"],
                    }
                    for c in chunks
                ],
                duration_seconds=video.duration_seconds,
            )
            text, usage = claude.complete_json(system=system, user=user, model=model)
            record_raw(
                db,
                job_id=job.id,
                endpoint="anthropic.messages",
                payload={"system": system, "user": user[:4000], "response": text[:8000]},
                item_id=video.youtube_video_id,
                settings=settings,
                provider="anthropic",
            )
            raw = parse_structure_response(text)
            normalized = normalize_structure(raw, duration_seconds=video.duration_seconds)
            _replace_structure(
                db,
                run=run,
                video=video,
                normalized=normalized,
                model=model,
                raw_text=text,
            )
            in_tok = int(usage.get("input_tokens") or 0)
            out_tok = int(usage.get("output_tokens") or 0)
            cost = estimate_cost_usd(in_tok, out_tok)
            run.status = "completed"
            run.input_tokens = in_tok
            run.output_tokens = out_tok
            run.cost_usd = cost
            run.finished_at = now_utc()
            run.error = None

            db.add(
                ProviderRun(
                    id=new_id(),
                    provider="anthropic",
                    actor_id=model,
                    videos_requested=1,
                    videos_successful=1,
                    videos_failed=0,
                    runtime_seconds=(now_utc() - started).total_seconds(),
                    estimated_cost_usd=cost,
                    retrieved_at=now_utc(),
                    provider_run_id=None,
                    ingestion_job_id=job.id,
                    extra={"input_tokens": in_tok, "output_tokens": out_tok, "stage": "structure"},
                )
            )

            job.status = "completed"
            job.item_count = len(normalized.get("sections") or [])
            job.skipped_count = 0
            job.error = None
            job.finished_at = now_utc()
            job.progress = {
                **(job.progress or {}),
                "stage": "done",
                "chunks": len(chunks),
                "sections": len(normalized.get("sections") or []),
                "video_id": video.id,
                "run_id": run.id,
                "archetype": normalized.get("archetype"),
                "input_tokens": in_tok,
                "output_tokens": out_tok,
            }
            db.commit()
            log.info(
                "analyze_job_finished",
                job_id=job.id,
                video_id=video.youtube_video_id,
                chunks=len(chunks),
                sections=job.item_count,
            )
        finally:
            if owns_client and hasattr(claude, "close"):
                claude.close()
    except Exception as exc:
        log.exception("analyze_job_failed", job_id=getattr(job, "id", None))
        db.rollback()
        job = db.get(IngestionJob, job.id)
        if job is None:
            return
        run = None
        try:
            video = video_for_analyze_job(db, job)
            if video:
                run = current_run(db, video.id)
        except Exception:
            run = None
        if run:
            run.status = "failed"
            run.error = str(exc)[:2000]
            run.finished_at = now_utc()
        job.status = "failed"
        job.error = str(exc)[:2000]
        job.finished_at = now_utc()
        job.progress = {**(job.progress or {}), "stage": "failed"}
        db.commit()
