from __future__ import annotations

from sqlalchemy.orm import Session

from app.comments.clean import normalize_comment_text
from app.comments.merge import merge_threads_by_id
from app.comments.normalize import comments_from_thread, normalize_comment_resource
from app.comments.policy import page_limit, select_videos_for_comments
from app.config import get_settings
from app.ingestion.persist import insert_video_snapshot, new_id, now_utc, record_raw, record_usage, upsert_video
from app.logging import get_logger
from app.models import Channel, Comment, CommentCollection, IngestionJob, Video, VideoPerformanceMetric
from app.services.youtube.client import QuotaExceeded, YouTubeAPIError, YouTubeClient
from app.services.youtube.normalize import normalize_video

log = get_logger("comments.pipeline")

ACTIVE_JOB = {"pending", "running", "retrying"}
SETTLED_JOB = {"completed", "failed"}
CLEARED_JOB = "cleared"
COMMENT_JOB_TYPES = ("fetch_comments", "classify_comments", "cluster_comments")
SKIP_STATUSES = {"collected", "comments_disabled"}
ORDERS = ("relevance", "time")
ALL_ORDER = ("time",)
ALL_MAX = 5000
ENQUEUE_MAX = 30
VIDEO_STATS_PARTS = "snippet,contentDetails,statistics,status,topicDetails"
STATS_BATCH = 50


def list_comment_jobs(db: Session, channel_id: str, *, limit: int = 40) -> list[IngestionJob]:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type.in_(COMMENT_JOB_TYPES),
            IngestionJob.status != CLEARED_JOB,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(limit)
        .all()
    )


def clear_settled_comment_jobs(db: Session, channel_id: str) -> int:
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type.in_(COMMENT_JOB_TYPES),
            IngestionJob.status.in_(SETTLED_JOB),
        )
        .all()
    )
    for job in rows:
        job.status = CLEARED_JOB
    db.commit()
    log.info("comment_jobs_cleared", channel_id=channel_id, count=len(rows))
    return len(rows)


def refresh_video_stats(
    db: Session,
    videos: list[Video],
    *,
    client: YouTubeClient,
    job_id: str | None = None,
) -> int:
    """Pull current videos.list statistics (including commentCount) without walking comments."""
    if not videos:
        return 0
    settings = get_settings()
    collected_at = now_utc()
    by_yt = {v.youtube_video_id: v for v in videos}
    channels: dict[str, Channel] = {}
    updated = 0
    ids = list(by_yt.keys())
    for i in range(0, len(ids), STATS_BATCH):
        chunk = ids[i : i + STATS_BATCH]
        payload = client.videos_list(part=VIDEO_STATS_PARTS, id=",".join(chunk), maxResults="50")
        record_raw(
            db,
            job_id=job_id,
            endpoint="videos.list",
            payload=payload,
            item_id=chunk[0],
            settings=settings,
        )
        for item in payload.get("items") or []:
            data = normalize_video(item)
            video = by_yt.get(data["youtube_video_id"])
            if video is None:
                continue
            channel = channels.get(video.channel_id)
            if channel is None:
                channel = db.get(Channel, video.channel_id)
                if channel is None:
                    continue
                channels[video.channel_id] = channel
            if data.get("channel_youtube_id") and data["channel_youtube_id"] != channel.youtube_channel_id:
                continue
            upsert_video(db, channel, data, collected_at=collected_at, settings=settings)
            insert_video_snapshot(
                db,
                video,
                job_id=job_id,
                observed_at=collected_at,
                subscriber_count=channel.subscriber_count,
            )
            updated += 1
    db.flush()
    return updated


def existing_open_job(db: Session, youtube_video_id: str) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == "fetch_comments",
            IngestionJob.input_ref == youtube_video_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .first()
    )


def _collection(db: Session, video_id: str) -> CommentCollection | None:
    return db.query(CommentCollection).filter_by(video_id=video_id).one_or_none()



def _ws_for_video(db: Session, video: Video) -> str:
    from app.models import Channel
    ch = db.get(Channel, video.channel_id)
    if not ch:
        raise ValueError(f"channel missing for video {video.id}")
    return ch.workspace_id

def enqueue_comment_job(
    db: Session,
    video: Video,
    *,
    policy: str,
    force: bool = False,
) -> IngestionJob | None:
    coll = _collection(db, video.id)
    if not force and coll and coll.status in SKIP_STATUSES:
        return None
    if existing_open_job(db, video.youtube_video_id):
        return None
    job = IngestionJob(
        id=new_id(),
        job_type="fetch_comments",
        status="pending",
        channel_id=video.channel_id,
        workspace_id=_ws_for_video(db, video),
        input_ref=video.youtube_video_id,
        provider="youtube",
        progress={
            "stage": "queued",
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
            "policy": policy,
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
    target: str = "missing",
    policy: str = "all",
    video_ids: list[str] | None = None,
    published_after=None,
    published_before=None,
    force: bool = False,
    limit: int | None = None,
) -> list[IngestionJob]:
    page_limit(policy)
    cap = min(limit or ENQUEUE_MAX, ENQUEUE_MAX)
    query = db.query(Video).filter(Video.channel_id == channel_id, Video.content_format == "long_form")
    if target == "selected" and video_ids:
        query = db.query(Video).filter(Video.channel_id == channel_id, Video.id.in_(video_ids))
    videos = query.order_by(Video.published_at.desc()).all()
    settings = get_settings()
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
    bucket_by_id = {p.video_id: p.performance_bucket for p in perfs}
    if target == "missing":
        collections = {
            c.video_id: c
            for c in db.query(CommentCollection).filter(CommentCollection.video_id.in_([v.id for v in videos] or ["__none__"])).all()
        }
        videos = [v for v in videos if not collections.get(v.id) or collections[v.id].status not in SKIP_STATUSES]
    else:
        videos = select_videos_for_comments(
            videos,
            target=target,
            relative_by_id=relative_by_id,
            bucket_by_id=bucket_by_id,
            video_ids=video_ids,
            published_after=published_after,
            published_before=published_before,
        )
    jobs: list[IngestionJob] = []
    for video in videos:
        job = enqueue_comment_job(db, video, policy=policy, force=force)
        if job:
            jobs.append(job)
        if len(jobs) >= cap:
            break
    db.commit()
    log.info("comment_jobs_enqueued", channel_id=channel_id, count=len(jobs), target=target, policy=policy)
    return jobs


def _walk_orders(policy: str) -> tuple[str, ...]:
    return ALL_ORDER if page_limit(policy) is None else ORDERS


def _page_threads(client: YouTubeClient, youtube_video_id: str, order: str, limit: int | None) -> list[dict]:
    items: list[dict] = []
    token = None
    remaining = limit if limit is not None else ALL_MAX
    while remaining > 0:
        params: dict = {
            "part": "snippet,replies",
            "videoId": youtube_video_id,
            "order": order,
            "maxResults": min(100, remaining),
            "textFormat": "plainText",
        }
        if token:
            params["pageToken"] = token
        page = client.comment_threads_list(**params)
        batch = page.get("items") or []
        items.extend(batch)
        remaining -= len(batch)
        token = page.get("nextPageToken")
        if not token or not batch:
            break
    return items if limit is None else items[:limit]


def _page_replies(client: YouTubeClient, parent_id: str) -> list[dict]:
    items: list[dict] = []
    token = None
    while True:
        params: dict = {
            "part": "snippet",
            "parentId": parent_id,
            "maxResults": 100,
            "textFormat": "plainText",
        }
        if token:
            params["pageToken"] = token
        page = client.comments_list(**params)
        batch = page.get("items") or []
        items.extend(batch)
        token = page.get("nextPageToken")
        if not token or not batch:
            break
    return items


def _upsert_comment(db: Session, video: Video, row, job_id: str | None) -> None:
    existing = (
        db.query(Comment)
        .filter_by(video_id=video.id, youtube_comment_id=row.youtube_comment_id)
        .one_or_none()
    )
    if existing is None:
        existing = Comment(id=new_id(), youtube_comment_id=row.youtube_comment_id, video_id=video.id)
        db.add(existing)
    existing.parent_youtube_id = row.parent_youtube_id
    existing.author_display_name = row.author_display_name
    existing.author_channel_id = row.author_channel_id
    existing.text_raw = row.text_raw
    existing.text_normalized = normalize_comment_text(row.text_raw)
    existing.like_count = row.like_count
    existing.published_at = row.published_at
    existing.updated_at_yt = row.updated_at
    existing.reply_count = row.reply_count
    existing.is_reply = row.is_reply
    existing.collected_at = now_utc()
    existing.source = row.source
    existing.raw_payload = row.raw_payload
    existing.ingestion_job_id = job_id


def fetch_one(db: Session, job: IngestionJob, client: YouTubeClient | None = None) -> IngestionJob:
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
        job.error = "Video not found for comment job"
        job.finished_at = now_utc()
        db.commit()
        return job

    policy = progress.get("policy") or "all"
    limit = page_limit(policy)
    orders = _walk_orders(policy)
    owns_client = client is None
    client = client or YouTubeClient(settings=settings)
    start_calls = len(client.calls)
    try:
        try:
            refresh_video_stats(db, [video], client=client, job_id=job.id)
            db.refresh(video)
        except QuotaExceeded:
            raise
        except YouTubeAPIError as exc:
            log.warning("comment_stats_refresh_failed", job_id=job.id, error=str(exc))
        groups: list[list[dict]] = []
        for order in orders:
            threads = _page_threads(client, video.youtube_video_id, order, limit)
            groups.append(threads)
            record_raw(
                db,
                job_id=job.id,
                endpoint=f"commentThreads.list:{order}",
                payload={"order": order, "items": threads},
                item_id=video.youtube_video_id,
                settings=settings,
            )
        merged = merge_threads_by_id(*groups)
        rows = []
        for thread in merged:
            rows.extend(comments_from_thread(thread))
            snippet = thread.get("snippet") or {}
            top = snippet.get("topLevelComment") or {}
            total = int(snippet.get("totalReplyCount") or 0)
            have = len((thread.get("replies") or {}).get("comments") or [])
            parent_id = top.get("id")
            if parent_id and total > have:
                extra = _page_replies(client, parent_id)
                record_raw(
                    db,
                    job_id=job.id,
                    endpoint="comments.list",
                    payload={"parentId": parent_id, "items": extra},
                    item_id=parent_id,
                    settings=settings,
                )
                for item in extra:
                    rows.append(normalize_comment_resource(item, video_youtube_id=video.youtube_video_id))
        seen: set[str] = set()
        unique = []
        for row in rows:
            if not row.youtube_comment_id or row.youtube_comment_id in seen:
                continue
            seen.add(row.youtube_comment_id)
            unique.append(row)
        for row in unique:
            _upsert_comment(db, video, row, job.id)
        top_n = sum(1 for r in unique if not r.is_reply)
        reply_n = sum(1 for r in unique if r.is_reply)
        coll = _collection(db, video.id)
        if coll is None:
            coll = CommentCollection(id=new_id(), video_id=video.id)
            db.add(coll)
        coll.status = "collected"
        coll.policy = policy
        coll.orders = list(orders)
        coll.top_level_count = top_n
        coll.reply_count = reply_n
        coll.youtube_comment_count = video.comment_count
        coll.last_error = None
        coll.collected_at = now_utc()
        coll.ingestion_job_id = job.id
        job.status = "completed"
        job.error = None
        job.item_count = len(unique)
        job.finished_at = now_utc()
        job.progress = {**progress, "stage": "done", "stored": len(unique)}
        log.info(
            "comment_job_finished",
            job_id=job.id,
            video_id=video.youtube_video_id,
            stored=len(unique),
            policy=policy,
        )
    except YouTubeAPIError as exc:
        disabled = (exc.reason or "") == "commentsDisabled"
        status = "comments_disabled" if disabled else "failed"
        coll = _collection(db, video.id)
        if coll is None:
            coll = CommentCollection(id=new_id(), video_id=video.id)
            db.add(coll)
        coll.status = status
        coll.policy = policy
        coll.last_error = str(exc)
        coll.ingestion_job_id = job.id
        job.status = "unavailable" if disabled else "failed"
        job.error = str(exc)
        job.finished_at = now_utc()
        log.info("comment_job_finished", job_id=job.id, video_id=video.youtube_video_id, status=status)
    finally:
        for call in client.calls[start_calls:]:
            record_usage(
                db,
                job_id=job.id,
                workspace_id=job.workspace_id,
                endpoint=call["endpoint"],
                quota_units=call["quota_units"],
                ok=call["ok"],
                status_code=call["status_code"],
            )
        if owns_client:
            client.close()
        db.commit()
    return job


def coverage_for_channel(db: Session, channel_id: str) -> dict:
    videos = db.query(Video).filter(Video.channel_id == channel_id, Video.content_format == "long_form").all()
    ids = [v.id for v in videos]
    collections = {
        c.video_id: c
        for c in db.query(CommentCollection).filter(CommentCollection.video_id.in_(ids or ["__none__"])).all()
    }
    comment_n = (
        db.query(Comment).filter(Comment.video_id.in_(ids or ["__none__"])).count() if ids else 0
    )
    collected = sum(1 for v in videos if collections.get(v.id) and collections[v.id].status == "collected")
    disabled = sum(1 for v in videos if collections.get(v.id) and collections[v.id].status == "comments_disabled")
    failed = sum(1 for v in videos if collections.get(v.id) and collections[v.id].status == "failed")
    pending = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type.in_(["fetch_comments", "classify_comments"]),
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .count()
    )
    missing = sum(1 for v in videos if v.id not in collections)
    pct = round(100.0 * collected / len(videos), 1) if videos else 0.0
    return {
        "longform_count": len(videos),
        "collected": collected,
        "comments_disabled": disabled,
        "failed": failed,
        "pending": pending,
        "missing": missing,
        "comment_count": comment_n,
        "coverage_pct": pct,
    }
