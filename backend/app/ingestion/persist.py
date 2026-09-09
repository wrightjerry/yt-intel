from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.config import Settings
from app.metrics.age import age_bucket, age_in_days, views_per_day
from app.metrics.duration import is_short
from app.metrics.engagement import comments_per_1000, engagement_proxy, likes_per_1000
from app.metrics.outliers import (
    classify_performance,
    mad,
    mean_views,
    median_views,
    percentile_rank,
    relative_performance,
    robust_z_score,
    rolling_predecessor_median,
    sample_std,
    z_score,
)
from app.metrics.titles import analyze_title
from app.models import (
    ApiRawResponse,
    ApiUsage,
    Channel,
    ChannelBaseline,
    ChannelSnapshot,
    IngestionJob,
    Video,
    VideoPerformanceMetric,
    VideoSnapshot,
)
from app.transcripts.content_format import classify_content_format


def new_id() -> str:
    return str(uuid4())


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def record_raw(
    db: Session,
    *,
    job_id: str | None,
    endpoint: str,
    payload: dict,
    item_id: str | None,
    settings: Settings,
    provider: str = "youtube",
) -> None:
    db.add(
        ApiRawResponse(
            id=new_id(),
            provider=provider,
            endpoint=endpoint,
            item_id=item_id,
            collected_at=now_utc(),
            processing_version=settings.ingest_processing_version
            if provider == "youtube"
            else settings.transcript_parser_version,
            payload=payload,
            ingestion_job_id=job_id,
        )
    )


def record_usage(
    db: Session,
    *,
    job_id: str | None,
    endpoint: str,
    quota_units: int,
    ok: bool,
    status_code: int | None,
    error: str | None = None,
    workspace_id: str | None = None,
) -> None:
    db.add(
        ApiUsage(
            id=new_id(),
            workspace_id=workspace_id,
            provider="youtube",
            endpoint=endpoint,
            quota_units=quota_units,
            ok=ok,
            status_code=status_code,
            occurred_at=now_utc(),
            ingestion_job_id=job_id,
            error=error,
        )
    )


def apply_derived_video_fields(video: Video, *, collected_at: datetime, settings: Settings) -> None:
    title_f = analyze_title(video.title)
    video.title_length = title_f.title_length
    video.title_word_count = title_f.title_word_count
    video.title_contains_number = title_f.title_contains_number
    video.title_contains_currency = title_f.title_contains_currency
    video.title_contains_question = title_f.title_contains_question
    video.title_contains_negative_language = title_f.title_contains_negative_language
    video.title_contains_positive_language = title_f.title_contains_positive_language
    video.is_short = is_short(video.duration_seconds, shorts_max_seconds=settings.shorts_max_seconds)
    video.content_format = classify_content_format(
        duration_seconds=video.duration_seconds,
        live_broadcast_content=video.live_broadcast_content,
        is_short=video.is_short,
        shorts_max_seconds=settings.shorts_max_seconds,
    )
    if video.published_at:
        video.age_in_days = age_in_days(video.published_at, collected_at)
    else:
        video.age_in_days = None
    video.views_per_day = views_per_day(video.view_count, video.age_in_days)
    video.likes_per_1000_views = likes_per_1000(video.like_count, video.view_count)
    video.comments_per_1000_views = comments_per_1000(video.comment_count, video.view_count)
    video.engagement_proxy = engagement_proxy(
        likes=video.like_count, comments=video.comment_count, views=video.view_count
    )


def upsert_channel(
    db: Session, data: dict, *, collected_at: datetime, workspace_id: str
) -> Channel:
    channel = (
        db.query(Channel)
        .filter_by(youtube_channel_id=data["youtube_channel_id"], workspace_id=workspace_id)
        .one_or_none()
    )
    if channel is None:
        channel = Channel(
            id=new_id(),
            youtube_channel_id=data["youtube_channel_id"],
            workspace_id=workspace_id,
        )
        db.add(channel)
    channel.title = data["title"]
    channel.description = data.get("description")
    channel.custom_url = data.get("custom_url")
    channel.country = data.get("country")
    channel.thumbnail_url = data.get("thumbnail_url")
    channel.uploads_playlist_id = data.get("uploads_playlist_id")
    channel.subscriber_count = data.get("subscriber_count")
    channel.hidden_subscriber_count = data.get("hidden_subscriber_count") or False
    channel.video_count = data.get("video_count")
    channel.view_count = data.get("view_count")
    channel.published_at = data.get("published_at")
    channel.stats_collected_at = collected_at
    channel.last_ingested_at = collected_at
    db.flush()
    return channel


def insert_channel_snapshot(
    db: Session, channel: Channel, *, job_id: str | None, observed_at: datetime
) -> None:
    db.add(
        ChannelSnapshot(
            id=new_id(),
            channel_id=channel.id,
            observed_at=observed_at,
            subscriber_count=channel.subscriber_count,
            view_count=channel.view_count,
            video_count=channel.video_count,
            source="youtube",
            ingestion_job_id=job_id,
        )
    )


def upsert_video(
    db: Session,
    channel: Channel,
    data: dict,
    *,
    collected_at: datetime,
    settings: Settings,
) -> Video:
    video = (
        db.query(Video)
        .filter_by(channel_id=channel.id, youtube_video_id=data["youtube_video_id"])
        .one_or_none()
    )
    if video is None:
        video = Video(
            id=new_id(),
            youtube_video_id=data["youtube_video_id"],
            channel_id=channel.id,
        )
        db.add(video)
    video.title = data["title"]
    video.description = data.get("description")
    video.published_at = data.get("published_at")
    video.thumbnail_url = data.get("thumbnail_url")
    video.duration_iso = data.get("duration_iso")
    video.duration_seconds = data.get("duration_seconds")
    video.category_id = data.get("category_id")
    video.tags = data.get("tags")
    video.default_language = data.get("default_language")
    video.default_audio_language = data.get("default_audio_language")
    video.live_broadcast_content = data.get("live_broadcast_content")
    video.privacy_status = data.get("privacy_status")
    video.embeddable = data.get("embeddable")
    video.topic_categories = data.get("topic_categories")
    video.view_count = data.get("view_count")
    video.like_count = data.get("like_count")
    video.comment_count = data.get("comment_count")
    video.stats_collected_at = collected_at
    video.availability = data.get("privacy_status") or "public"
    apply_derived_video_fields(video, collected_at=collected_at, settings=settings)
    db.flush()
    return video


def insert_video_snapshot(
    db: Session,
    video: Video,
    *,
    job_id: str | None,
    observed_at: datetime,
    subscriber_count: int | None,
) -> None:
    db.add(
        VideoSnapshot(
            id=new_id(),
            video_id=video.id,
            observed_at=observed_at,
            view_count=video.view_count,
            like_count=video.like_count,
            comment_count=video.comment_count,
            channel_subscriber_count_at_observation=subscriber_count,
            source="youtube",
            ingestion_job_id=job_id,
        )
    )


def _longform(videos: list[Video]) -> list[Video]:
    return [v for v in videos if not v.is_short and v.view_count is not None]


def _upsert_baseline(
    db: Session,
    channel_id: str,
    reference_group: str,
    views: list[float],
    *,
    version: str,
    calculated_at: datetime,
) -> ChannelBaseline:
    row = (
        db.query(ChannelBaseline)
        .filter_by(channel_id=channel_id, reference_group=reference_group, calculation_version=version)
        .one_or_none()
    )
    if row is None:
        row = ChannelBaseline(
            id=new_id(),
            channel_id=channel_id,
            reference_group=reference_group,
            calculation_version=version,
        )
        db.add(row)
    row.video_count = len(views)
    row.median_views = median_views(views)
    row.mean_views = mean_views(views)
    row.stddev_views = sample_std(views)
    row.mad_views = mad(views)
    row.calculated_at = calculated_at
    return row


def _upsert_perf(
    db: Session,
    video: Video,
    *,
    reference_group: str,
    views_cohort: list[float],
    median: float | None,
    age_bucket_median: float | None,
    subscriber_count: int | None,
    version: str,
    calculated_at: datetime,
    settings: Settings,
) -> None:
    row = (
        db.query(VideoPerformanceMetric)
        .filter_by(video_id=video.id, reference_group=reference_group, calculation_version=version)
        .one_or_none()
    )
    if row is None:
        row = VideoPerformanceMetric(
            id=new_id(),
            video_id=video.id,
            reference_group=reference_group,
            calculation_version=version,
        )
        db.add(row)
    views = float(video.view_count) if video.view_count is not None else None
    ratio = relative_performance(video.view_count, median)
    row.relative_performance = ratio
    row.percentile_rank = percentile_rank(video.view_count, views_cohort) if views is not None else None
    row.z_score = z_score(views, views_cohort) if views is not None else None
    row.robust_z_score = robust_z_score(views, views_cohort) if views is not None else None
    row.performance_bucket = classify_performance(ratio, settings)
    row.age_bucket = age_bucket(video.age_in_days)
    row.age_bucket_relative_performance = relative_performance(video.view_count, age_bucket_median)
    if video.view_count is not None and subscriber_count and subscriber_count > 0:
        row.subscriber_ratio = video.view_count / subscriber_count
    else:
        row.subscriber_ratio = None
    row.calculated_at = calculated_at


def recalculate_channel_metrics(db: Session, channel: Channel, settings: Settings) -> None:
    calculated_at = now_utc()
    videos = db.query(Video).filter_by(channel_id=channel.id).all()
    longform = _longform(videos)
    all_views = [float(v.view_count) for v in longform]
    channel_median = median_views(all_views)
    _upsert_baseline(
        db,
        channel.id,
        "all_longform",
        all_views,
        version=settings.calculation_version,
        calculated_at=calculated_at,
    )

    bucket_medians: dict[str, float | None] = {}
    buckets: dict[str, list[float]] = {}
    for v in longform:
        b = age_bucket(v.age_in_days)
        if b:
            buckets.setdefault(b, []).append(float(v.view_count))
    for label, vals in buckets.items():
        bucket_medians[label] = median_views(vals) if len(vals) >= settings.min_bucket_n else None

    payload = [
        {"id": v.youtube_video_id, "published_at": v.published_at, "view_count": v.view_count}
        for v in longform
        if v.published_at is not None
    ]

    for video in videos:
        if video.is_short or video.view_count is None:
            continue
        bucket_label = age_bucket(video.age_in_days)
        _upsert_perf(
            db,
            video,
            reference_group="all_longform",
            views_cohort=all_views,
            median=channel_median,
            age_bucket_median=bucket_medians.get(bucket_label) if bucket_label else None,
            subscriber_count=channel.subscriber_count,
            version=settings.calculation_version,
            calculated_at=calculated_at,
            settings=settings,
        )
        prev_med = rolling_predecessor_median(
            payload,
            video_id=video.youtube_video_id,
            n=20,
            min_n=settings.previous_n_min,
        )
        _upsert_perf(
            db,
            video,
            reference_group="previous_20",
            views_cohort=all_views,
            median=prev_med,
            age_bucket_median=bucket_medians.get(bucket_label) if bucket_label else None,
            subscriber_count=channel.subscriber_count,
            version=settings.calculation_version,
            calculated_at=calculated_at,
            settings=settings,
        )
