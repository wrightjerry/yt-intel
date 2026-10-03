"""Workspace market read-model join (Phase 6A)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.content.analysis import ANALYSIS_VERSION, ELIGIBLE_QUALITY, OUTLIER_BUCKETS
from app.content.pipeline import framework_model
from app.content.structure import STRUCTURE_PROMPT_VERSION
from app.content.title_formulas import alignment_for, classify_title
from app.market.cohorts import get_cohort_map
from app.market.constants import COHORT_EMERGING, TAXONOMY_VERSION
from app.models import (
    Channel,
    CommentCollection,
    ContentAnalysisRun,
    ContentStructureSummary,
    ThumbnailAnalysis,
    ThumbnailAsset,
    Transcript,
    Video,
    VideoPerformanceMetric,
)
from app.thumbnails.cohorts import token_overlap
from app.thumbnails.extract import PROMPT_VERSION as THUMB_PROMPT_VERSION
from app.thumbnails.pipeline import thumbnail_model

RECENT_DAYS = 90


def _settings(settings: Settings | None = None) -> Settings:
    return settings or get_settings()


def _workspace_channels(db: Session, workspace_id: str) -> list[Channel]:
    return (
        db.query(Channel)
        .filter(Channel.workspace_id == workspace_id, Channel.archived_at.is_(None))
        .order_by(Channel.title.asc())
        .all()
    )


def _perf_map(
    db: Session,
    video_ids: Sequence[str],
    *,
    calc_version: str,
) -> dict[str, VideoPerformanceMetric]:
    if not video_ids:
        return {}
    return {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_(list(video_ids)),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == calc_version,
        )
        .all()
    }


def _structure_map(
    db: Session,
    video_ids: Sequence[str],
    *,
    model: str,
) -> dict[str, ContentStructureSummary]:
    if not video_ids:
        return {}
    runs = {
        r.video_id: r
        for r in db.query(ContentAnalysisRun)
        .filter(
            ContentAnalysisRun.video_id.in_(list(video_ids)),
            ContentAnalysisRun.analysis_version == ANALYSIS_VERSION,
            ContentAnalysisRun.status == "completed",
        )
        .all()
    }
    if not runs:
        return {}
    run_ids = [r.id for r in runs.values()]
    summaries = (
        db.query(ContentStructureSummary)
        .filter(
            ContentStructureSummary.run_id.in_(run_ids),
            ContentStructureSummary.prompt_version == STRUCTURE_PROMPT_VERSION,
            ContentStructureSummary.model == model,
        )
        .all()
    )
    # Prefer summary keyed by video_id where run matches
    out: dict[str, ContentStructureSummary] = {}
    run_by_id = {r.id: r for r in runs.values()}
    for s in summaries:
        run = run_by_id.get(s.run_id)
        if run and run.video_id == s.video_id:
            out[s.video_id] = s
    return out


def _thumb_analysis_map(
    db: Session,
    video_ids: Sequence[str],
    *,
    model: str,
) -> dict[str, ThumbnailAnalysis]:
    if not video_ids:
        return {}
    assets = (
        db.query(ThumbnailAsset)
        .filter(
            ThumbnailAsset.video_id.in_(list(video_ids)),
            ThumbnailAsset.is_current.is_(True),
            ThumbnailAsset.status == "stored",
        )
        .all()
    )
    if not assets:
        return {}
    hashes = list({a.image_hash for a in assets if a.image_hash})
    by_hash: dict[str, ThumbnailAnalysis] = {}
    if hashes:
        analyses = (
            db.query(ThumbnailAnalysis)
            .filter(
                ThumbnailAnalysis.image_hash.in_(hashes),
                ThumbnailAnalysis.prompt_version == THUMB_PROMPT_VERSION,
                ThumbnailAnalysis.model == model,
                ThumbnailAnalysis.status == "completed",
            )
            .order_by(ThumbnailAnalysis.created_at.desc())
            .all()
        )
        for a in analyses:
            by_hash.setdefault(a.image_hash, a)
    out: dict[str, ThumbnailAnalysis] = {}
    for asset in assets:
        hit = by_hash.get(asset.image_hash)
        if hit:
            out[asset.video_id] = hit
    return out


def _transcript_quality_map(db: Session, video_ids: Sequence[str]) -> dict[str, str | None]:
    if not video_ids:
        return {}
    return {
        t.video_id: t.quality_status
        for t in db.query(Transcript).filter(Transcript.video_id.in_(list(video_ids))).all()
    }


def _comment_collection_ids(db: Session, video_ids: Sequence[str]) -> set[str]:
    if not video_ids:
        return set()
    rows = (
        db.query(CommentCollection.video_id)
        .filter(
            CommentCollection.video_id.in_(list(video_ids)),
            CommentCollection.status == "collected",
        )
        .all()
    )
    return {r[0] for r in rows}


def _row_from_parts(
    *,
    workspace_id: str,
    channel: Channel,
    video: Video,
    perf: VideoPerformanceMetric,
    cohort: str | None,
    structure: ContentStructureSummary | None,
    thumb: ThumbnailAnalysis | None,
    transcript_quality: str | None,
    has_comments: bool,
) -> dict[str, Any]:
    archetype = structure.archetype if structure else None
    title_formula = classify_title(video.title)
    title_alignment = alignment_for(title_formula, archetype)
    overlap = token_overlap(video.title, thumb.visible_text) if thumb else None
    return {
        "workspace_id": workspace_id,
        "channel_id": channel.id,
        "channel_title": channel.title,
        "channel_cohort": cohort,
        "video_id": video.id,
        "youtube_video_id": video.youtube_video_id,
        "title": video.title,
        "published_at": video.published_at,
        "duration_seconds": video.duration_seconds,
        "view_count": video.view_count,
        "views_per_day": video.views_per_day,
        "relative_performance": perf.relative_performance,
        "percentile_rank": perf.percentile_rank,
        "performance_bucket": perf.performance_bucket,
        "age_bucket": perf.age_bucket,
        "age_bucket_relative_performance": perf.age_bucket_relative_performance,
        "subscriber_ratio": perf.subscriber_ratio,
        "content_archetype": archetype,
        "title_formula": title_formula,
        "title_alignment": title_alignment,
        "thumb_archetype": thumb.primary_archetype if thumb else None,
        "thumb_layout": thumb.layout if thumb else None,
        "thumb_emotion": thumb.primary_emotion if thumb else None,
        "title_thumb_relationship": thumb.title_thumb_relationship if thumb else None,
        "face_present": thumb.face_present if thumb else None,
        "logo_present": thumb.logo_present if thumb else None,
        "numbers_present": thumb.numbers_present if thumb else None,
        "text_density": thumb.text_density if thumb else None,
        "overlap_score": overlap,
        "has_transcript_good": transcript_quality in ELIGIBLE_QUALITY,
        "is_structured": structure is not None,
        "is_thumb_analyzed": thumb is not None,
        "has_comment_collection": has_comments,
        "taxonomy_version": TAXONOMY_VERSION,
    }


def iter_market_videos(
    db: Session,
    workspace_id: str,
    *,
    min_relative_performance: float | None = None,
    cohort: str | None = None,
    channel_ids: Sequence[str] | None = None,
    published_after: datetime | None = None,
    published_before: datetime | None = None,
    has_structure: bool | None = None,
    has_thumb_analysis: bool | None = None,
    prefer_emerging: bool = False,
    limit: int = 100,
    offset: int = 0,
    sort: str = "rel_perf",
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return (page, total) of unified market video rows with a perf metric."""
    s = _settings(settings)
    channels = _workspace_channels(db, workspace_id)
    if not channels:
        return [], 0
    by_id = {c.id: c for c in channels}
    allowed = set(by_id)
    if channel_ids:
        wanted = set(channel_ids) & allowed
        if not wanted:
            return [], 0
        allowed = wanted
    cohort_map = get_cohort_map(db, workspace_id)
    if prefer_emerging:
        allowed = {cid for cid in allowed if cohort_map.get(cid) == COHORT_EMERGING}
        if not allowed:
            return [], 0
    if cohort:
        if cohort == "unassigned":
            allowed = {cid for cid in allowed if not cohort_map.get(cid)}
        else:
            allowed = {cid for cid in allowed if cohort_map.get(cid) == cohort}
        if not allowed:
            return [], 0

    videos = (
        db.query(Video)
        .filter(Video.channel_id.in_(list(allowed)), Video.content_format == "long_form")
        .all()
    )
    if not videos:
        return [], 0
    if published_after:
        videos = [v for v in videos if v.published_at and v.published_at >= published_after]
    if published_before:
        videos = [v for v in videos if v.published_at and v.published_at <= published_before]
    if not videos:
        return [], 0

    ids = [v.id for v in videos]
    perfs = _perf_map(db, ids, calc_version=s.calculation_version)
    # Population: long-form with a performance row
    videos = [v for v in videos if v.id in perfs]
    if not videos:
        return [], 0
    if min_relative_performance is not None:
        videos = [
            v
            for v in videos
            if perfs[v.id].relative_performance is not None
            and float(perfs[v.id].relative_performance) >= min_relative_performance
        ]
    if not videos:
        return [], 0

    ids = [v.id for v in videos]
    fw_model = framework_model(s)
    th_model = thumbnail_model(s)
    structures = _structure_map(db, ids, model=fw_model)
    thumbs = _thumb_analysis_map(db, ids, model=th_model)
    tq = _transcript_quality_map(db, ids)
    comments = _comment_collection_ids(db, ids)

    if has_structure is True:
        videos = [v for v in videos if v.id in structures]
    elif has_structure is False:
        videos = [v for v in videos if v.id not in structures]
    if has_thumb_analysis is True:
        videos = [v for v in videos if v.id in thumbs]
    elif has_thumb_analysis is False:
        videos = [v for v in videos if v.id not in thumbs]
    if not videos:
        return [], 0

    def sort_key(v: Video) -> tuple:
        p = perfs[v.id]
        rel = float(p.relative_performance) if p.relative_performance is not None else -1.0
        pub = v.published_at or datetime.min.replace(tzinfo=timezone.utc)
        if sort == "published":
            return (pub, rel)
        # default rel_perf desc, then published desc
        return (rel, pub)

    videos.sort(key=sort_key, reverse=True)
    total = len(videos)
    page = videos[offset : offset + max(0, limit)]
    rows = [
        _row_from_parts(
            workspace_id=workspace_id,
            channel=by_id[v.channel_id],
            video=v,
            perf=perfs[v.id],
            cohort=cohort_map.get(v.channel_id),
            structure=structures.get(v.id),
            thumb=thumbs.get(v.id),
            transcript_quality=tq.get(v.id),
            has_comments=v.id in comments,
        )
        for v in page
    ]
    return rows, total


def build_overview(db: Session, workspace_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    s = _settings(settings)
    channels = _workspace_channels(db, workspace_id)
    channel_ids = [c.id for c in channels]
    if not channel_ids:
        return {
            "channels_total": 0,
            "channels_with_structure": 0,
            "channels_with_thumb_analysis": 0,
            "longform_videos": 0,
            "longform_with_perf": 0,
            "recent_90d": 0,
            "recent_breakouts": 0,
            "taxonomy_version": TAXONOMY_VERSION,
            "calculation_version": s.calculation_version,
        }

    videos = (
        db.query(Video)
        .filter(Video.channel_id.in_(channel_ids), Video.content_format == "long_form")
        .all()
    )
    ids = [v.id for v in videos]
    perfs = _perf_map(db, ids, calc_version=s.calculation_version)
    fw_model = framework_model(s)
    th_model = thumbnail_model(s)
    structures = _structure_map(db, ids, model=fw_model) if ids else {}
    thumbs = _thumb_analysis_map(db, ids, model=th_model) if ids else {}

    cutoff = datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)
    recent = [v for v in videos if v.published_at and v.published_at >= cutoff and v.id in perfs]
    breakouts = [
        v
        for v in recent
        if perfs[v.id].performance_bucket in OUTLIER_BUCKETS
    ]

    ch_with_structure = {structures[vid].channel_id for vid in structures}
    ch_with_thumb = {thumbs[vid].channel_id for vid in thumbs}

    return {
        "channels_total": len(channels),
        "channels_with_structure": len(ch_with_structure & set(channel_ids)),
        "channels_with_thumb_analysis": len(ch_with_thumb & set(channel_ids)),
        "longform_videos": len(videos),
        "longform_with_perf": len(perfs),
        "recent_90d": len(recent),
        "recent_breakouts": len(breakouts),
        "taxonomy_version": TAXONOMY_VERSION,
        "calculation_version": s.calculation_version,
    }
