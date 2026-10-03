from __future__ import annotations

import os
import threading
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_session_factory
from app.ingestion.pipeline import ingest_channel
from app.logging import get_logger
from app.models import IngestionJob
from app.transcripts.pipeline import fetch_one as fetch_transcript
from app.comments.pipeline import fetch_one as fetch_comments
from app.comments.classify_pipeline import classify_one as classify_comments
from app.comments.demand_pipeline import cluster_one as cluster_comments
from app.content.pipeline import analyze_one as analyze_content
from app.thumbnails.pipeline import analyze_one as analyze_thumbnail
from app.thumbnails.pipeline import fetch_one as fetch_thumbnail

log = get_logger("jobs.worker")

_stop = threading.Event()
_threads: list[threading.Thread] = []
_reclaim_lock = threading.Lock()


def pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def should_reclaim_running_job(
    progress: dict | None,
    *,
    my_pid: int,
    alive: Callable[[int], bool] = pid_is_alive,
) -> bool:
    """True when no living process owns this running job.

    uvicorn --reload kills the in-process worker. Classify can run longer than
    stale_classify_seconds without touching updated_at, so age-based reclaim
    either steals a live job or leaves a dead one stuck. Owner PID is the signal.
    """
    raw = (progress or {}).get("worker_pid")
    try:
        owner = int(raw) if raw is not None else None
    except (TypeError, ValueError):
        owner = None
    if owner is None:
        return True
    if owner == my_pid:
        return False
    return not alive(owner)


def stamp_worker_pid(job: IngestionJob, pid: int | None = None) -> None:
    progress = dict(job.progress or {})
    progress["worker_pid"] = pid if pid is not None else os.getpid()
    job.progress = progress


def reclaim_orphaned_running_jobs(db: Session) -> int:
    my_pid = os.getpid()
    n = 0
    for job in db.query(IngestionJob).filter(IngestionJob.status == "running").all():
        if not should_reclaim_running_job(job.progress, my_pid=my_pid):
            continue
        job.status = "retrying"
        job.error = None
        progress = dict(job.progress or {})
        progress["resume_note"] = "Worker process died; resuming from already-stored work"
        progress.pop("worker_pid", None)
        job.progress = progress
        n += 1
    if n:
        db.commit()
        log.info("orphaned_jobs_reclaimed", count=n)
    return n


def reclaim_stale_jobs(db: Session, stale_seconds: int, *, job_type: str | None = None) -> int:
    """Jobs left in running after a process kill still hold a playlist checkpoint.

    Flip them to retrying so the worker can resume from job.progress.
    Transcript fetches may run longer than ingest page ticks.
    """
    extra = ""
    params: dict = {"secs": stale_seconds}
    if job_type:
        extra = " AND job_type = :job_type"
        params["job_type"] = job_type
    result = db.execute(
        text(
            f"""
            UPDATE ingestion_jobs
            SET status = 'retrying',
                error = 'Stale running job reclaimed; resuming from checkpoint'
            WHERE status = 'running'
              AND updated_at < NOW() - CAST(:secs AS integer) * INTERVAL '1 second'
              {extra}
            RETURNING id
            """
        ),
        params,
    )
    ids = result.fetchall()
    db.commit()
    if ids:
        log.info("stale_jobs_reclaimed", count=len(ids))
    return len(ids)


def claim_next_job(db: Session, *, max_per_workspace: int | None = None) -> IngestionJob | None:
    # Prefer short channel-refresh ingest over long LLM analyze/classify queues
    # so "Refresh stats" is not starved behind Extract structure jobs.
    # Soft per-workspace running cap keeps one account from filling every worker.
    settings = get_settings()
    cap = settings.workspace_max_running_jobs if max_per_workspace is None else max_per_workspace
    cap = max(1, int(cap))
    row = db.execute(
        text(
            """
            UPDATE ingestion_jobs
            SET status = 'running'
            WHERE id = (
                SELECT j.id FROM ingestion_jobs j
                WHERE j.status IN ('pending', 'retrying')
                  AND (
                    SELECT COUNT(*) FROM ingestion_jobs r
                    WHERE r.workspace_id = j.workspace_id
                      AND r.status = 'running'
                  ) < :max_per_ws
                ORDER BY
                  CASE j.job_type
                    WHEN 'ingest_channel' THEN 0
                    WHEN 'fetch_transcript' THEN 1
                    WHEN 'fetch_comments' THEN 2
                    ELSE 3
                  END,
                  j.created_at
                FOR UPDATE OF j SKIP LOCKED
                LIMIT 1
            )
            RETURNING id
            """
        ),
        {"max_per_ws": cap},
    ).first()
    if not row:
        return None
    job = db.get(IngestionJob, row[0])
    if job is not None:
        stamp_worker_pid(job)
    db.commit()
    return job


def _maybe_reclaim(db: Session) -> None:
    """Only one worker thread reclaims at a time to avoid stampedes."""
    if not _reclaim_lock.acquire(blocking=False):
        return
    try:
        settings = get_settings()
        reclaim_orphaned_running_jobs(db)
        reclaim_stale_jobs(db, settings.stale_running_seconds, job_type="ingest_channel")
        reclaim_stale_jobs(db, settings.stale_transcript_seconds, job_type="fetch_transcript")
        reclaim_stale_jobs(db, settings.stale_comment_seconds, job_type="fetch_comments")
        reclaim_stale_jobs(db, settings.stale_classify_seconds, job_type="classify_comments")
        reclaim_stale_jobs(db, settings.stale_cluster_seconds, job_type="cluster_comments")
        reclaim_stale_jobs(db, settings.stale_analyze_seconds, job_type="analyze_content")
        reclaim_stale_jobs(db, settings.stale_thumbnail_fetch_seconds, job_type="fetch_thumbnail")
        reclaim_stale_jobs(db, settings.stale_thumbnail_analyze_seconds, job_type="analyze_thumbnail")
    finally:
        _reclaim_lock.release()


def process_one(db: Session) -> bool:
    _maybe_reclaim(db)
    job = claim_next_job(db)
    if not job:
        return False
    try:
        _dispatch_job(db, job)
    except Exception as exc:
        log.exception("job_dispatch_failed", job_id=job.id, job_type=job.job_type)
        # Don't leave claimed jobs stuck as running forever
        try:
            job.status = "failed"
            job.error = f"Worker crash: {exc}"[:2000]
            from app.ingestion.persist import now_utc

            job.finished_at = now_utc()
            progress = dict(job.progress or {})
            progress["stage"] = "failed"
            progress["label"] = "Failed"
            job.progress = progress
            db.commit()
        except Exception:
            log.exception("job_fail_mark_failed", job_id=job.id)
            db.rollback()
    return True


def _dispatch_job(db: Session, job: IngestionJob) -> None:
    if job.job_type == "ingest_channel":
        ingest_channel(db, job)
    elif job.job_type == "fetch_transcript":
        fetch_transcript(db, job)
    elif job.job_type == "fetch_comments":
        fetch_comments(db, job)
    elif job.job_type == "classify_comments":
        classify_comments(db, job)
    elif job.job_type == "cluster_comments":
        cluster_comments(db, job)
    elif job.job_type == "analyze_content":
        from app.comments.claude import ClaudeClient

        client = ClaudeClient()
        try:
            analyze_content(db, job, client=client)
        finally:
            client.close()
    elif job.job_type == "fetch_thumbnail":
        fetch_thumbnail(db, job)
    elif job.job_type == "analyze_thumbnail":
        from app.comments.claude import ClaudeClient

        client = ClaudeClient()
        try:
            analyze_thumbnail(db, job, client=client)
        finally:
            client.close()
    elif job.job_type == "run_discovery":
        from app.discovery.pipeline import run_discovery_job

        run_discovery_job(db, job)
    elif job.job_type == "research_project":
        from app.production.pipeline import run_research_job

        run_research_job(db, job)
    elif job.job_type == "generate_script":
        from app.production.script import run_generate_script_job

        run_generate_script_job(db, job)
    elif job.job_type == "revise_script":
        from app.production.script_revise import run_revise_script_job

        run_revise_script_job(db, job)
    elif job.job_type == "generate_voice":
        from app.production.voice import run_generate_voice_job

        run_generate_voice_job(db, job)
    elif job.job_type == "revalidate_claims":
        from app.production.freshness import run_revalidate_claims_job

        run_revalidate_claims_job(db, job)
    elif job.job_type == "claim_backfill":
        from app.production.claim_backfill import run_claim_backfill_job

        run_claim_backfill_job(db, job)
    else:
        job.status = "failed"
        job.error = f"Unknown job_type {job.job_type}"
        db.commit()


def worker_loop(worker_index: int = 0) -> None:
    settings = get_settings()
    factory = get_session_factory()
    log.info("worker_started", worker_index=worker_index)
    while not _stop.is_set():
        db = factory()
        try:
            did = process_one(db)
        except Exception:
            log.exception("worker_loop_error", worker_index=worker_index)
            did = False
        finally:
            db.close()
        if not did:
            _stop.wait(settings.worker_poll_seconds)


def start_worker() -> None:
    global _threads
    alive = [t for t in _threads if t.is_alive()]
    if alive:
        return
    _stop.clear()
    n = max(1, int(get_settings().worker_concurrency))
    _threads = []
    for i in range(n):
        t = threading.Thread(
            target=worker_loop,
            name=f"yt-intel-worker-{i}",
            args=(i,),
            daemon=True,
        )
        t.start()
        _threads.append(t)
    log.info("workers_started", count=n)


def stop_worker() -> None:
    _stop.set()
    for t in _threads:
        t.join(timeout=5)
