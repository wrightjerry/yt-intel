from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job, assert_can_spend_youtube_quota
from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.auth.ownership import require_channel, require_video
from app.comments.classify import summarize_visibility, visibility_for_comment
from app.comments.classify_pipeline import enqueue_classify_for_videos, remaining_to_classify
from app.comments.demand import ALL_FAMILIES, related_wordings
from app.comments.demand_pipeline import enqueue_demand_job
from app.models.demand import CommentCluster, CommentClusterMember
from app.comments.pipeline import (
    clear_settled_comment_jobs,
    coverage_for_channel,
    enqueue_for_channel,
    list_comment_jobs,
    refresh_video_stats,
)
from app.comments.policy import POLICY_LIMITS
from app.db.session import get_db
from app.ingestion.persist import record_usage
from app.models import (
    Channel,
    Comment,
    CommentClassification,
    CommentCollection,
    IngestionJob,
    Video,
    VideoPerformanceMetric,
)
from app.schemas import (
    CommentChannelSummary,
    CommentClassifyRequest,
    CommentClassifySummary,
    CommentCoverage,
    CommentFetchRequest,
    CommentListOut,
    CommentOut,
    CommentRefreshCountsRequest,
    CommentVideoRow,
    DemandBoardOut,
    DemandClusterCommentOut,
    DemandClusterDetail,
    DemandClusterRow,
    TranscriptJobOut,
)
from app.config import get_settings
from app.services.youtube.client import QuotaExceeded, YouTubeAPIError, YouTubeClient

router = APIRouter()

TARGETS = {"missing", "all", "outliers", "top_10", "bottom_20", "selected", "date_range"}


@router.get("/comments/overview", response_model=list[CommentChannelSummary])
def comments_overview(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channels = (
        db.query(Channel)
        .filter(Channel.archived_at.is_(None), Channel.workspace_id == ctx.workspace_id)
        .order_by(Channel.title.asc())
        .all()
    )
    out: list[CommentChannelSummary] = []
    for c in channels:
        cov = coverage_for_channel(db, c.id)
        out.append(
            CommentChannelSummary(
                id=c.id,
                youtube_channel_id=c.youtube_channel_id,
                title=c.title,
                thumbnail_url=c.thumbnail_url,
                **cov,
            )
        )
    return out


@router.get("/channels/{channel_id}/comments/coverage", response_model=CommentCoverage)
def comments_coverage(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return coverage_for_channel(db, channel.id)


@router.get("/channels/{channel_id}/comments/jobs", response_model=list[TranscriptJobOut])
def comment_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=40, le=200),
):
    require_channel(db, ctx.workspace_id, channel_id)
    jobs = list_comment_jobs(db, channel_id, limit=limit)
    yt_ids = [j.input_ref for j in jobs if j.input_ref]
    videos = {
        v.youtube_video_id: v
        for v in db.query(Video).filter(Video.youtube_video_id.in_(yt_ids or ["__none__"])).all()
    }
    items: list[TranscriptJobOut] = []
    for j in jobs:
        video = videos.get(j.input_ref or "")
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
                youtube_video_id=video.youtube_video_id if video else j.input_ref,
                quality_status=None,
            )
        )
    return items


@router.post("/channels/{channel_id}/comments/jobs/clear")
def clear_comment_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return {"cleared": clear_settled_comment_jobs(db, channel.id)}


@router.get("/channels/{channel_id}/comments/videos", response_model=list[CommentVideoRow])
def comment_videos(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    status: str | None = None,
):
    require_channel(db, ctx.workspace_id, channel_id)
    settings = get_settings()
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.content_format == "long_form")
        .order_by(Video.published_at.desc())
        .all()
    )
    collections = {
        c.video_id: c
        for c in db.query(CommentCollection).filter(CommentCollection.video_id.in_([v.id for v in videos] or ["__none__"])).all()
    }
    perfs = {
        p.video_id: p.relative_performance
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_([v.id for v in videos] or ["__none__"]),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    class_counts = dict(
        db.query(CommentClassification.video_id, func.count())
        .filter(CommentClassification.video_id.in_([v.id for v in videos] or ["__none__"]))
        .group_by(CommentClassification.video_id)
        .all()
    )
    rows: list[CommentVideoRow] = []
    for v in videos:
        coll = collections.get(v.id)
        st = coll.status if coll else "missing"
        if status and st != status:
            continue
        stored = (coll.top_level_count if coll else 0) + (coll.reply_count if coll else 0)
        classified = int(class_counts.get(v.id, 0))
        pending = 0
        if st == "collected" and stored > classified:
            pending = remaining_to_classify(db, v, force=False)
        rows.append(
            CommentVideoRow(
                id=v.id,
                youtube_video_id=v.youtube_video_id,
                title=v.title,
                published_at=v.published_at,
                comment_count=v.comment_count,
                stats_collected_at=v.stats_collected_at,
                collected_top_level=coll.top_level_count if coll else 0,
                collected_replies=coll.reply_count if coll else 0,
                status=st,
                relative_performance=perfs.get(v.id),
                classified_count=classified,
                classify_pending=pending,
            )
        )
    return rows


@router.get("/videos/{video_id}/comments", response_model=CommentListOut)
def video_comments(
    video_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=5000, le=5000),
):
    video = require_video(db, ctx.workspace_id, video_id)
    rows = (
        db.query(Comment)
        .filter(Comment.video_id == video_id)
        .order_by(Comment.is_reply.asc(), Comment.like_count.desc(), Comment.published_at.desc())
        .limit(limit)
        .all()
    )
    classified = {
        c.comment_id: c
        for c in db.query(CommentClassification).filter(CommentClassification.video_id == video_id).all()
    }
    video_classified = bool(classified)
    annotated: list[dict] = []
    out: list[CommentOut] = []
    for c in rows:
        cl = classified.get(c.id)
        labels = list(cl.labels or []) if cl else None
        vis = visibility_for_comment(c, labels=labels, video_classified=video_classified)
        shown_labels = labels or []
        annotated.append({**vis, "labels": shown_labels})
        out.append(
            CommentOut(
                id=c.id,
                youtube_comment_id=c.youtube_comment_id,
                parent_youtube_id=c.parent_youtube_id,
                author_display_name=c.author_display_name,
                text_raw=c.text_raw,
                like_count=c.like_count,
                published_at=c.published_at,
                is_reply=c.is_reply,
                reply_count=c.reply_count,
                labels=shown_labels,
                topic=cl.topic if cl else None,
                question=cl.question if cl else None,
                missing_info=cl.missing_info if cl else None,
                classify_state=vis["classify_state"],
                skip_reason=vis["skip_reason"],
            )
        )
    counts = summarize_visibility(annotated)
    job = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == "classify_comments",
            IngestionJob.input_ref == video.youtube_video_id,
            IngestionJob.status == "completed",
        )
        .order_by(IngestionJob.finished_at.desc())
        .first()
    )
    progress = dict(job.progress or {}) if job else {}
    model = None
    prompt_version = progress.get("prompt_version")
    if classified:
        sample = next(iter(classified.values()))
        model = sample.model
        prompt_version = prompt_version or sample.prompt_version
    summary = CommentClassifySummary(
        **counts,
        input_tokens=progress.get("input_tokens"),
        output_tokens=progress.get("output_tokens"),
        prompt_version=prompt_version,
        model=model,
    )
    return CommentListOut(comments=out, summary=summary)


@router.post("/channels/{channel_id}/comments/fetch")
def fetch_comments(
    channel_id: str,
    body: CommentFetchRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    if body.target not in TARGETS:
        raise HTTPException(400, f"target must be one of {sorted(TARGETS)}")
    if body.policy not in POLICY_LIMITS:
        raise HTTPException(400, f"policy must be one of {sorted(POLICY_LIMITS)}")
    if body.target == "selected" and not body.video_ids:
        raise HTTPException(400, "video_ids required for selected target")
    assert_can_enqueue_job(db, ctx.workspace_id)
    assert_can_spend_youtube_quota(db, ctx.workspace_id)
    jobs = enqueue_for_channel(
        db,
        channel.id,
        target=body.target,
        policy=body.policy,
        video_ids=body.video_ids,
        published_after=body.published_after,
        published_before=body.published_before,
        force=body.force,
        limit=body.limit,
    )
    return {"enqueued": len(jobs), "job_ids": [j.id for j in jobs]}


@router.post("/channels/{channel_id}/comments/refresh-counts")
def refresh_comment_counts(
    channel_id: str,
    body: CommentRefreshCountsRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    require_channel(db, ctx.workspace_id, channel_id)
    query = db.query(Video).filter(Video.channel_id == channel_id, Video.content_format == "long_form")
    if body.video_ids:
        query = query.filter(Video.id.in_(body.video_ids))
    videos = query.all()
    if body.video_ids and len(videos) != len(set(body.video_ids)):
        raise HTTPException(400, "One or more video_ids were not found on this channel")
    assert_can_spend_youtube_quota(db, ctx.workspace_id)
    client = YouTubeClient()
    try:
        start = len(client.calls)
        updated = refresh_video_stats(db, videos, client=client)
        for call in client.calls[start:]:
            record_usage(
                db,
                job_id=None,
                endpoint=call["endpoint"],
                quota_units=call["quota_units"],
                ok=call["ok"],
                status_code=call["status_code"],
                workspace_id=ctx.workspace_id,
            )
        db.commit()
        return {"updated": updated, "requested": len(videos)}
    except QuotaExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except YouTubeAPIError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        client.close()


@router.post("/channels/{channel_id}/comments/classify")
def classify_comments(
    channel_id: str,
    body: CommentClassifyRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    if not body.video_ids:
        raise HTTPException(400, "video_ids required")
    if not get_settings().anthropic_api_key:
        raise HTTPException(400, "ANTHROPIC_API_KEY is not set")
    assert_can_enqueue_job(db, ctx.workspace_id)
    jobs = enqueue_classify_for_videos(db, channel.id, body.video_ids, force=body.force)
    return {"enqueued": len(jobs), "job_ids": [j.id for j in jobs]}


def _cluster_row(cluster: CommentCluster) -> DemandClusterRow:
    return DemandClusterRow(
        id=cluster.id,
        family=cluster.family,
        title=cluster.title,
        comment_count=cluster.comment_count,
        video_count=cluster.video_count,
        like_sum=cluster.like_sum,
        score=cluster.score,
    )


@router.get("/channels/{channel_id}/comments/demand", response_model=DemandBoardOut)
def demand_board(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    family: str | None = Query(default=None),
):
    require_channel(db, ctx.workspace_id, channel_id)
    if family and family not in ALL_FAMILIES:
        raise HTTPException(400, "Unknown demand family")
    q = db.query(CommentCluster).filter(CommentCluster.channel_id == channel_id)
    if family:
        q = q.filter(CommentCluster.family == family)
    clusters = q.order_by(CommentCluster.score.desc(), CommentCluster.comment_count.desc()).all()
    family_counts = {key: 0 for key in ALL_FAMILIES}
    all_rows = db.query(CommentCluster).filter(CommentCluster.channel_id == channel_id).all()
    for row in all_rows:
        family_counts[row.family] = family_counts.get(row.family, 0) + 1
    latest = max(all_rows, key=lambda r: r.built_at) if all_rows else None
    model = None
    if latest and latest.ingestion_job_id:
        job = db.get(IngestionJob, latest.ingestion_job_id)
        if job and job.progress:
            model = job.progress.get("model")
    return DemandBoardOut(
        families=family_counts,
        clusters=[_cluster_row(c) for c in clusters],
        built_at=latest.built_at if latest else None,
        model=str(model) if model else None,
        version=latest.version if latest else None,
    )


@router.get("/channels/{channel_id}/comments/demand/clusters/{cluster_id}", response_model=DemandClusterDetail)
def demand_cluster_detail(
    channel_id: str,
    cluster_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    require_channel(db, ctx.workspace_id, channel_id)
    cluster = db.get(CommentCluster, cluster_id)
    if not cluster or cluster.channel_id != channel_id:
        raise HTTPException(404, "Cluster not found")
    members = db.query(CommentClusterMember).filter(CommentClusterMember.cluster_id == cluster_id).all()
    comment_ids = [m.comment_id for m in members]
    comments = (
        db.query(Comment).filter(Comment.id.in_(comment_ids)).all() if comment_ids else []
    )
    comments_by_id = {c.id: c for c in comments}
    classified = {
        c.comment_id: c
        for c in db.query(CommentClassification).filter(CommentClassification.comment_id.in_(comment_ids or ["__none__"])).all()
    }
    videos = {
        v.id: v
        for v in db.query(Video).filter(Video.id.in_({c.video_id for c in comments} or {"__none__"})).all()
    }
    out_comments: list[DemandClusterCommentOut] = []
    word_members: list[dict] = []
    for member in members:
        comment = comments_by_id.get(member.comment_id)
        if not comment:
            continue
        cl = classified.get(comment.id)
        labels = list(cl.labels or []) if cl else []
        vis = visibility_for_comment(comment, labels=labels if cl else None, video_classified=True)
        video = videos.get(comment.video_id)
        out_comments.append(
            DemandClusterCommentOut(
                id=comment.id,
                youtube_comment_id=comment.youtube_comment_id,
                parent_youtube_id=comment.parent_youtube_id,
                author_display_name=comment.author_display_name,
                text_raw=comment.text_raw,
                like_count=comment.like_count,
                published_at=comment.published_at,
                is_reply=comment.is_reply,
                reply_count=comment.reply_count,
                labels=labels,
                topic=cl.topic if cl else None,
                question=cl.question if cl else None,
                missing_info=cl.missing_info if cl else None,
                classify_state=vis["classify_state"],
                skip_reason=vis["skip_reason"],
                video_id=comment.video_id,
                video_title=video.title if video else None,
            )
        )
        word_members.append({"text": member.text, "likes": comment.like_count})
    out_comments.sort(key=lambda c: (-c.like_count, c.published_at.isoformat() if c.published_at else ""))
    return DemandClusterDetail(
        cluster=_cluster_row(cluster),
        wordings=related_wordings(word_members),
        comments=out_comments,
    )


@router.post("/channels/{channel_id}/comments/demand")
def build_demand(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    if not get_settings().voyage_api_key:
        raise HTTPException(400, "VOYAGE_API_KEY is not set")
    assert_can_enqueue_job(db, ctx.workspace_id)
    job = enqueue_demand_job(db, channel.id)
    if job is None:
        return {"enqueued": 0, "job_ids": []}
    return {"enqueued": 1, "job_ids": [job.id]}
