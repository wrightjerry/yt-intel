from __future__ import annotations

from sqlalchemy.orm import Session

from app.comments.classify import (
    PROMPT_VERSION,
    chunks,
    content_hash,
    parse_model_text,
    select_for_classification,
)
from app.comments.claude import ClaudeClient, ClaudeCompleter, ClaudeError
from app.comments.prompt import SYSTEM_PROMPT, user_prompt
from app.config import get_settings
from app.ingestion.persist import new_id, now_utc, record_raw
from app.logging import get_logger
from app.models import (
    Comment,
    CommentClassification,
    CommentCollection,
    IngestionJob,
    ProviderRun,
    Video,
)

log = get_logger("comments.classify_pipeline")

ACTIVE_JOB = {"pending", "running", "retrying"}
ENQUEUE_MAX = 30
INPUT_USD_PER_MTOK = 1.0
OUTPUT_USD_PER_MTOK = 5.0


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens / 1_000_000) * INPUT_USD_PER_MTOK + (output_tokens / 1_000_000) * OUTPUT_USD_PER_MTOK


def existing_open_job(db: Session, youtube_video_id: str) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == "classify_comments",
            IngestionJob.input_ref == youtube_video_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .first()
    )


def remaining_to_classify(db: Session, video: Video, *, force: bool = False) -> int:
    comments = db.query(Comment).filter_by(video_id=video.id).all()
    if not comments:
        return 0
    if force:
        return len(comments)
    already = {
        row.content_hash
        for row in db.query(CommentClassification).filter(CommentClassification.video_id == video.id).all()
        if row.prompt_version == PROMPT_VERSION
    }
    return len(select_for_classification(comments, already_hashed=already))



def _ws_for_video(db: Session, video: Video) -> str:
    from app.models import Channel
    ch = db.get(Channel, video.channel_id)
    if not ch:
        raise ValueError(f"channel missing for video {video.id}")
    return ch.workspace_id

def enqueue_classify_job(db: Session, video: Video, *, force: bool = False) -> IngestionJob | None:
    coll = db.query(CommentCollection).filter_by(video_id=video.id).one_or_none()
    if not coll or coll.status != "collected":
        return None
    if existing_open_job(db, video.youtube_video_id):
        return None
    if remaining_to_classify(db, video, force=force) == 0:
        return None
    job = IngestionJob(
        id=new_id(),
        job_type="classify_comments",
        status="pending",
        channel_id=video.channel_id,
        workspace_id=_ws_for_video(db, video),
        input_ref=video.youtube_video_id,
        provider="anthropic",
        progress={
            "stage": "queued",
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
            "force": force,
            "prompt_version": PROMPT_VERSION,
        },
    )
    db.add(job)
    db.flush()
    return job


def enqueue_classify_for_videos(
    db: Session,
    channel_id: str,
    video_ids: list[str],
    *,
    force: bool = False,
) -> list[IngestionJob]:
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.id.in_(video_ids))
        .order_by(Video.published_at.desc())
        .all()
    )
    jobs: list[IngestionJob] = []
    for video in videos:
        job = enqueue_classify_job(db, video, force=force)
        if job:
            jobs.append(job)
        if len(jobs) >= ENQUEUE_MAX:
            break
    db.commit()
    log.info("classify_jobs_enqueued", channel_id=channel_id, count=len(jobs))
    return jobs


def _upsert_classification(
    db: Session,
    comment: Comment,
    parsed: dict,
    *,
    model: str,
    job_id: str,
    raw: dict,
) -> None:
    digest = content_hash(comment.text_raw, PROMPT_VERSION)
    row = db.query(CommentClassification).filter_by(comment_id=comment.id).one_or_none()
    if row is None:
        row = CommentClassification(id=new_id(), comment_id=comment.id, video_id=comment.video_id)
        db.add(row)
    row.labels = parsed.get("labels") or []
    row.topic = parsed.get("topic")
    row.question = parsed.get("question")
    row.missing_info = parsed.get("missing_info")
    row.content_hash = digest
    row.prompt_version = PROMPT_VERSION
    row.model = model
    row.classified_at = now_utc()
    row.raw_payload = raw
    row.ingestion_job_id = job_id


def classify_one(db: Session, job: IngestionJob, client: ClaudeCompleter | None = None) -> IngestionJob:
    settings = get_settings()
    job.attempts = (job.attempts or 0) + 1
    job.started_at = job.started_at or now_utc()
    progress = dict(job.progress or {})
    db.commit()

    video: Video | None = None
    if progress.get("video_id"):
        video = db.get(Video, progress["video_id"])
    if video is None and job.input_ref:
        video = db.query(Video).filter_by(youtube_video_id=job.input_ref).one_or_none()
    if video is None:
        job.status = "failed"
        job.error = "Video not found for classify job"
        job.finished_at = now_utc()
        db.commit()
        return job

    comments = db.query(Comment).filter_by(video_id=video.id).all()
    existing = {
        row.comment_id: row
        for row in db.query(CommentClassification).filter(CommentClassification.video_id == video.id).all()
    }
    force = bool(progress.get("force"))
    already = set()
    if not force:
        already = {
            row.content_hash
            for row in existing.values()
            if row.prompt_version == PROMPT_VERSION
        }
    selected = select_for_classification(comments, already_hashed=already)
    owns = client is None
    client = client or ClaudeClient(settings=settings)
    model = settings.anthropic_model
    started = now_utc()
    input_tokens = 0
    output_tokens = 0
    stored = 0
    try:
        if not selected:
            job.status = "completed"
            job.error = None
            job.item_count = 0
            job.skipped_count = len(comments)
            job.finished_at = now_utc()
            job.progress = {**progress, "stage": "done", "classified": 0, "reason": "nothing_to_classify"}
            db.commit()
            return job
        job.progress = {
            **progress,
            "stage": "classifying",
            "classified": 0,
            "to_classify": len(selected),
        }
        db.commit()
        for i, batch in enumerate(chunks(selected), start=1):
            payload_items = [
                {
                    "id": c.youtube_comment_id,
                    "likes": c.like_count,
                    "is_reply": c.is_reply,
                    "text": c.text_raw,
                }
                for c in batch
            ]
            text, usage = client.complete_json(
                system=SYSTEM_PROMPT,
                user=user_prompt(payload_items),
                model=model,
            )
            input_tokens += int(usage.get("input_tokens") or 0)
            output_tokens += int(usage.get("output_tokens") or 0)
            record_raw(
                db,
                job_id=job.id,
                endpoint="anthropic.messages",
                payload={"text": text, "usage": usage},
                item_id=video.youtube_video_id,
                settings=settings,
                provider="anthropic",
            )
            parsed_rows = parse_model_text(text)
            parsed_by_id = {row["id"]: row for row in parsed_rows}
            for comment in batch:
                parsed = parsed_by_id.get(comment.youtube_comment_id) or {
                    "id": comment.youtube_comment_id,
                    "labels": [],
                    "topic": None,
                    "question": None,
                    "missing_info": None,
                }
                _upsert_classification(
                    db,
                    comment,
                    parsed,
                    model=model,
                    job_id=job.id,
                    raw=parsed,
                )
                stored += 1
            job.item_count = stored
            job.skipped_count = max(0, len(comments) - stored)
            job.progress = {
                **progress,
                "stage": "classifying",
                "classified": stored,
                "to_classify": len(selected),
                "batch": i,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            }
            db.commit()
        elapsed = (now_utc() - started).total_seconds()
        db.add(
            ProviderRun(
                id=new_id(),
                provider="anthropic",
                actor_id=model,
                videos_requested=1,
                videos_successful=1,
                videos_failed=0,
                runtime_seconds=elapsed,
                estimated_cost_usd=estimate_cost_usd(input_tokens, output_tokens),
                retrieved_at=now_utc(),
                provider_run_id=None,
                ingestion_job_id=job.id,
                extra={"input_tokens": input_tokens, "output_tokens": output_tokens, "classified": stored},
            )
        )
        job.status = "completed"
        job.error = None
        job.item_count = stored
        job.skipped_count = max(0, len(comments) - stored)
        job.finished_at = now_utc()
        job.progress = {
            **progress,
            "stage": "done",
            "classified": stored,
            "to_classify": len(selected),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
        log.info("classify_job_finished", job_id=job.id, video_id=video.youtube_video_id, stored=stored)
    except ClaudeError as exc:
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        log.info("classify_job_finished", job_id=job.id, status="failed")
    finally:
        if owns and hasattr(client, "close"):
            client.close()
        db.commit()
    return job
