from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.persist import (
    insert_channel_snapshot,
    insert_video_snapshot,
    new_id,
    now_utc,
    recalculate_channel_metrics,
    record_raw,
    record_usage,
    upsert_channel,
    upsert_video,
)
from app.logging import get_logger
from app.models import Channel, ChannelSnapshot, IngestionJob
from app.services.youtube.client import QuotaExceeded, YouTubeAPIError, YouTubeClient
from app.services.youtube.normalize import normalize_channel, normalize_video, playlist_video_ids
from app.services.youtube.resolve import ChannelNotFound, resolve_channel

log = get_logger("ingestion.pipeline")

VIDEO_PARTS = "snippet,contentDetails,statistics,status,topicDetails"


class IngestionError(Exception):
    pass


def _flush_client_usage(db: Session, client: YouTubeClient, job: IngestionJob) -> None:
    for call in client.calls:
        record_usage(
            db,
            job_id=job.id,
            workspace_id=job.workspace_id,
            endpoint=call["endpoint"],
            quota_units=call["quota_units"],
            ok=call["ok"],
            status_code=call["status_code"],
        )
    client.calls.clear()


def _checkpoint(db: Session, job: IngestionJob, progress: dict) -> None:
    job.progress = progress
    db.commit()


def _dedupe(ids: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for vid in ids:
        if vid not in seen:
            seen.add(vid)
            unique.append(vid)
    return unique


def ingest_channel(db: Session, job: IngestionJob, client: YouTubeClient | None = None) -> IngestionJob:
    settings = get_settings()
    owns = client is None
    client = client or YouTubeClient(settings=settings)
    progress = dict(job.progress or {})
    collected_at = now_utc()
    if progress.get("stats_collected_at"):
        from datetime import datetime

        collected_at = datetime.fromisoformat(progress["stats_collected_at"])

    try:
        log.info("ingestion_started", job_id=job.id, input=job.input_ref, resume=bool(progress.get("playlist_id")))
        job.status = "running"
        if job.started_at is None:
            job.started_at = collected_at
        job.attempts = (job.attempts or 0) + 1
        job.error = None
        db.commit()

        channel: Channel | None = db.get(Channel, job.channel_id) if job.channel_id else None
        if channel is None or not progress.get("youtube_channel_id"):
            raw_channel_item = resolve_channel(client, job.input_ref or "")
            _flush_client_usage(db, client, job)
            record_raw(
                db,
                job_id=job.id,
                endpoint="channels.list",
                payload=raw_channel_item,
                item_id=raw_channel_item.get("id"),
                settings=settings,
            )
            channel_data = normalize_channel(raw_channel_item)
            channel = upsert_channel(
                db, channel_data, collected_at=collected_at, workspace_id=job.workspace_id
            )
            job.channel_id = channel.id
            existing_snap = (
                db.query(ChannelSnapshot).filter_by(ingestion_job_id=job.id).first()
            )
            if existing_snap is None:
                insert_channel_snapshot(db, channel, job_id=job.id, observed_at=collected_at)
            progress.update(
                {
                    "stage": "enumerate_uploads",
                    "youtube_channel_id": channel.youtube_channel_id,
                    "playlist_id": channel.uploads_playlist_id,
                    "stats_collected_at": collected_at.isoformat(),
                }
            )
            _checkpoint(db, job, progress)

        playlist_id = channel.uploads_playlist_id or progress.get("playlist_id")
        if not playlist_id:
            raise IngestionError("Channel has no uploads playlist")

        video_ids: list[str] = list(progress.get("video_ids") or [])
        if not progress.get("enumeration_complete"):
            page_token = progress.get("next_page_token")
            pages = int(progress.get("pages") or 0)
            while True:
                params = {
                    "part": "contentDetails,status",
                    "playlistId": playlist_id,
                    "maxResults": "50",
                }
                if page_token:
                    params["pageToken"] = page_token
                page = client.playlist_items_list(**params)
                _flush_client_usage(db, client, job)
                record_raw(
                    db,
                    job_id=job.id,
                    endpoint="playlistItems.list",
                    payload=page,
                    item_id=playlist_id,
                    settings=settings,
                )
                video_ids.extend(playlist_video_ids(page))
                pages += 1
                next_token = page.get("nextPageToken")
                complete = not next_token or pages >= settings.youtube_max_playlist_pages
                progress.update(
                    {
                        "stage": "enumerate_uploads",
                        "playlist_id": playlist_id,
                        "youtube_channel_id": channel.youtube_channel_id,
                        "video_ids": video_ids,
                        "next_page_token": next_token,
                        "pages": pages,
                        "enumeration_complete": complete,
                        "stats_collected_at": progress.get("stats_collected_at") or collected_at.isoformat(),
                    }
                )
                _checkpoint(db, job, progress)
                if complete:
                    if pages >= settings.youtube_max_playlist_pages:
                        log.info("playlist_page_cap", pages=pages, job_id=job.id)
                    break
                page_token = next_token

        unique_ids = _dedupe(video_ids)
        skipped: list[str] = list(progress.get("skipped_ids") or [])
        stored = int(progress.get("stored") or 0)
        start = int(progress.get("next_video_index") or 0)
        log.info("videos_retrieved", job_id=job.id, count=len(unique_ids), resume_index=start)

        for i in range(start, len(unique_ids), 50):
            batch = unique_ids[i : i + 50]
            payload = client.videos_list(
                part=VIDEO_PARTS,
                id=",".join(batch),
                maxResults="50",
            )
            _flush_client_usage(db, client, job)
            record_raw(
                db,
                job_id=job.id,
                endpoint="videos.list",
                payload=payload,
                item_id=channel.youtube_channel_id,
                settings=settings,
            )
            returned = {item["id"]: item for item in (payload.get("items") or [])}
            for vid in batch:
                item = returned.get(vid)
                if not item:
                    skipped.append(vid)
                    continue
                data = normalize_video(item)
                if data.get("channel_youtube_id") and data["channel_youtube_id"] != channel.youtube_channel_id:
                    skipped.append(vid)
                    continue
                video = upsert_video(db, channel, data, collected_at=collected_at, settings=settings)
                insert_video_snapshot(
                    db,
                    video,
                    job_id=job.id,
                    observed_at=collected_at,
                    subscriber_count=channel.subscriber_count,
                )
                stored += 1
            progress.update(
                {
                    "stage": "videos.list",
                    "enumeration_complete": True,
                    "video_ids": unique_ids,
                    "next_video_index": i + 50,
                    "stored": stored,
                    "skipped_ids": skipped,
                    "playlist_id": playlist_id,
                    "youtube_channel_id": channel.youtube_channel_id,
                    "stats_collected_at": progress.get("stats_collected_at") or collected_at.isoformat(),
                }
            )
            job.item_count = stored
            job.skipped_count = len(skipped)
            _checkpoint(db, job, progress)

        progress["stage"] = "metrics"
        _checkpoint(db, job, progress)
        recalculate_channel_metrics(db, channel, settings)

        job.item_count = stored
        job.skipped_count = len(skipped)
        job.finished_at = now_utc()
        if skipped:
            job.status = "partially_completed"
            job.error = f"Skipped {len(skipped)} video ids (deleted, private, or mismatched channel)"
        else:
            job.status = "completed"
            job.error = None
        progress = {**progress, "stage": "done", "stored": stored, "skipped": skipped[:50]}
        job.progress = progress
        db.commit()
        log.info("ingestion_completed", job_id=job.id, stored=stored, skipped=len(skipped))
        from app.transcripts.pipeline import enqueue_after_ingest

        if channel is not None:
            enqueue_after_ingest(db, channel.id)
        return job

    except QuotaExceeded as exc:
        _flush_client_usage(db, client, job)
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        db.commit()
        log.info("quota_exceeded", job_id=job.id)
        raise
    except (ChannelNotFound, YouTubeAPIError, IngestionError, ValueError) as exc:
        _flush_client_usage(db, client, job)
        job.status = "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        db.commit()
        log.info("ingestion_failed", job_id=job.id, error=str(exc))
        return job
    except Exception:
        db.rollback()
        job.status = "failed"
        job.error = "Unexpected ingestion error"
        job.finished_at = now_utc()
        db.commit()
        log.exception("ingestion_crash", job_id=job.id)
        raise
    finally:
        if owns:
            client.close()


def enqueue_ingest(db: Session, raw_input: str, *, workspace_id: str) -> IngestionJob:
    job = IngestionJob(
        id=new_id(),
        job_type="ingest_channel",
        status="pending",
        workspace_id=workspace_id,
        input_ref=raw_input.strip(),
        provider="youtube",
        progress={"stage": "queued"},
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


INGEST_JOB_TYPE = "ingest_channel"
OPEN_JOB = frozenset({"pending", "running", "retrying"})
SETTLED_INGEST_JOB = frozenset({"completed", "failed", "partially_completed"})
CLEARED_JOB = "cleared"


def list_ingest_jobs(db: Session, channel_id: str, *, limit: int = 40) -> list[IngestionJob]:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == INGEST_JOB_TYPE,
            IngestionJob.status != CLEARED_JOB,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(limit)
        .all()
    )


def clear_settled_ingest_jobs(db: Session, channel_id: str) -> int:
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == INGEST_JOB_TYPE,
            IngestionJob.status.in_(SETTLED_INGEST_JOB),
        )
        .all()
    )
    for job in rows:
        job.status = CLEARED_JOB
    db.commit()
    log.info("ingest_jobs_cleared", channel_id=channel_id, count=len(rows))
    return len(rows)


def list_open_jobs(
    db: Session, *, limit: int = 50, workspace_id: str | None = None
) -> list[IngestionJob]:
    q = db.query(IngestionJob).filter(IngestionJob.status.in_(OPEN_JOB))
    if workspace_id is not None:
        q = q.filter(IngestionJob.workspace_id == workspace_id)
    return q.order_by(IngestionJob.created_at.asc()).limit(limit).all()
