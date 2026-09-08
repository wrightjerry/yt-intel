from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.auth.ownership import require_channel, require_video
from app.config import get_settings
from app.content.analysis import ANALYSIS_VERSION
from app.content.cohorts import build_cohorts_board
from app.content.titles_board import build_titles_board
from app.content.pipeline import (
    clear_settled_analyze_jobs,
    cohort15_video_ids,
    coverage_for_channel,
    enqueue_for_videos,
    framework_model,
    is_structured,
    list_analyze_jobs,
    list_eligible_videos,
    open_jobs_by_video_id,
    structure_summary_for_run,
    ui_analysis_status,
)
from app.db.session import get_db
from app.models import (
    ContentAnalysisRun,
    ContentStructureSection,
    ContentStructureSummary,
    Transcript,
    Video,
    VideoPerformanceMetric,
)
from app.schemas import (
    FrameworkAnalyzeRequest,
    FrameworkCohortColumn,
    FrameworkCohortsOut,
    FrameworkCohortVideoRow,
    FrameworkCoverage,
    FrameworkTitlesColumn,
    FrameworkTitlesOut,
    FrameworkTitlesVideoRow,
    FrameworkStructureDetail,
    FrameworkStructureListRow,
    FrameworkStructureSectionOut,
    FrameworkStructureSummaryOut,
    FrameworkStructureTiming,
    FrameworkStructureVideoMeta,
    FrameworkVideoRow,
    TranscriptJobOut,
)

router = APIRouter(tags=["frameworks"])


@router.get("/channels/{channel_id}/frameworks/coverage", response_model=FrameworkCoverage)
def frameworks_coverage(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return coverage_for_channel(db, channel.id)


@router.get("/channels/{channel_id}/frameworks/cohorts", response_model=FrameworkCohortsOut)
def frameworks_cohorts(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    raw = build_cohorts_board(db, channel.id)
    cohorts: dict[str, FrameworkCohortColumn] = {}
    for key, col in raw["cohorts"].items():
        cohorts[key] = FrameworkCohortColumn(
            n=col["n"],
            median_hook_seconds=col["median_hook_seconds"],
            top_archetype=col["top_archetype"],
            top_archetype_share=col["top_archetype_share"],
            top_hook_device=col["top_hook_device"],
            top_hook_device_share=col["top_hook_device_share"],
            median_first_stake_start=col["median_first_stake_start"],
            videos=[FrameworkCohortVideoRow(**v) for v in col["videos"]],
        )
    return FrameworkCohortsOut(
        channel_id=raw["channel_id"],
        prompt_version=raw["prompt_version"],
        cohorts=cohorts,
    )


@router.get("/channels/{channel_id}/frameworks/titles", response_model=FrameworkTitlesOut)
def frameworks_titles(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    raw = build_titles_board(db, channel.id)
    cohorts: dict[str, FrameworkTitlesColumn] = {}
    for key, col in raw["cohorts"].items():
        cohorts[key] = FrameworkTitlesColumn(
            n=col["n"],
            top_formula=col["top_formula"],
            top_formula_share=col["top_formula_share"],
            alignment_rate=col["alignment_rate"],
            mismatch_n=col["mismatch_n"],
            median_title_words=col["median_title_words"],
            question_rate=col["question_rate"],
            videos=[FrameworkTitlesVideoRow(**v) for v in col["videos"]],
        )
    return FrameworkTitlesOut(
        channel_id=raw["channel_id"],
        formula_version=raw["formula_version"],
        cohorts=cohorts,
    )


@router.get("/channels/{channel_id}/frameworks/videos", response_model=list[FrameworkVideoRow])
def frameworks_videos(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    require_channel(db, ctx.workspace_id, channel_id)
    settings = get_settings()
    model = framework_model(settings)
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.content_format == "long_form")
        .order_by(Video.published_at.desc())
        .all()
    )
    if not videos:
        return []
    ids = [v.id for v in videos]
    transcripts = {
        t.video_id: t for t in db.query(Transcript).filter(Transcript.video_id.in_(ids)).all()
    }
    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_(ids),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    runs = {
        r.video_id: r
        for r in db.query(ContentAnalysisRun)
        .filter(ContentAnalysisRun.channel_id == channel_id, ContentAnalysisRun.analysis_version == ANALYSIS_VERSION)
        .all()
    }
    open_jobs = open_jobs_by_video_id(db, channel_id)
    summaries = {
        s.video_id: s
        for s in db.query(ContentStructureSummary)
        .filter(ContentStructureSummary.channel_id == channel_id)
        .all()
    }
    rows: list[FrameworkVideoRow] = []
    for v in videos:
        t = transcripts.get(v.id)
        quality = t.quality_status if t else None
        if quality not in {"excellent", "good", "usable"} and v.id not in runs:
            continue
        run = runs.get(v.id)
        p = perfs.get(v.id)
        status = ui_analysis_status(db, video_id=v.id, run=run, open_job=open_jobs.get(v.id), model=model)
        summary = summaries.get(v.id) if run and is_structured(db, run, model=model) else None
        rows.append(
            FrameworkVideoRow(
                id=v.id,
                youtube_video_id=v.youtube_video_id,
                title=v.title,
                published_at=v.published_at,
                duration_seconds=v.duration_seconds,
                relative_performance=p.relative_performance if p else None,
                performance_bucket=p.performance_bucket if p else None,
                transcript_quality=quality,
                analysis_status=status,
                chunk_count=int(run.chunk_count) if run else 0,
                cost_usd=run.cost_usd if run and status == "structured" else (run.cost_usd if run else None),
                last_run_at=run.finished_at if run else None,
                analyzed=status == "structured",
                archetype=summary.archetype if summary else None,
            )
        )
    return rows


@router.get("/channels/{channel_id}/frameworks/structure/videos", response_model=list[FrameworkStructureListRow])
def frameworks_structure_videos(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    require_channel(db, ctx.workspace_id, channel_id)
    settings = get_settings()
    model = framework_model(settings)
    videos = list_eligible_videos(db, channel_id)
    if not videos:
        return []
    ids = [v.id for v in videos]
    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_(ids),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    runs = {
        r.video_id: r
        for r in db.query(ContentAnalysisRun)
        .filter(ContentAnalysisRun.channel_id == channel_id, ContentAnalysisRun.analysis_version == ANALYSIS_VERSION)
        .all()
    }
    open_jobs = open_jobs_by_video_id(db, channel_id)
    rows: list[FrameworkStructureListRow] = []
    for v in videos:
        run = runs.get(v.id)
        p = perfs.get(v.id)
        status = ui_analysis_status(db, video_id=v.id, run=run, open_job=open_jobs.get(v.id), model=model)
        summary = structure_summary_for_run(db, run, model=model) if status == "structured" else None
        rows.append(
            FrameworkStructureListRow(
                id=v.id,
                title=v.title,
                relative_performance=p.relative_performance if p else None,
                performance_bucket=p.performance_bucket if p else None,
                structure_status=status,
                archetype=summary.archetype if summary else None,
            )
        )
    return rows


@router.get("/channels/{channel_id}/frameworks/structure", response_model=FrameworkStructureDetail)
def frameworks_structure_detail(
    channel_id: str,
    video_id: str = Query(...),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    video = require_video(db, ctx.workspace_id, video_id)
    if video.channel_id != channel.id:
        raise HTTPException(404, "Video not found on this channel")
    settings = get_settings()
    model = framework_model(settings)
    run = (
        db.query(ContentAnalysisRun)
        .filter_by(video_id=video.id, analysis_version=ANALYSIS_VERSION)
        .one_or_none()
    )
    open_jobs = open_jobs_by_video_id(db, channel_id)
    status = ui_analysis_status(db, video_id=video.id, run=run, open_job=open_jobs.get(video.id), model=model)
    p = (
        db.query(VideoPerformanceMetric)
        .filter_by(
            video_id=video.id,
            reference_group="all_longform",
            calculation_version=settings.calculation_version,
        )
        .one_or_none()
    )
    summary_row = structure_summary_for_run(db, run, model=model) if status == "structured" else None
    sections_out: list[FrameworkStructureSectionOut] = []
    summary_out = None
    if summary_row and run:
        for sec in (
            db.query(ContentStructureSection)
            .filter_by(run_id=run.id)
            .order_by(ContentStructureSection.section_index.asc())
            .all()
        ):
            try:
                devices = json.loads(sec.devices_json or "[]")
            except json.JSONDecodeError:
                devices = []
            if not isinstance(devices, list):
                devices = []
            sections_out.append(
                FrameworkStructureSectionOut(
                    section_index=sec.section_index,
                    role=sec.role,
                    start_seconds=sec.start_seconds,
                    end_seconds=sec.end_seconds,
                    pct_duration=sec.pct_duration,
                    function_text=sec.function_text or "",
                    devices=[str(d) for d in devices],
                    evidence_quote=sec.evidence_quote or "",
                    evidence_start=sec.evidence_start,
                    evidence_end=sec.evidence_end,
                )
            )
        summary_out = FrameworkStructureSummaryOut(
            archetype=summary_row.archetype,
            archetype_rationale=summary_row.archetype_rationale or "",
            model=summary_row.model,
            prompt_version=summary_row.prompt_version,
            cost_usd=run.cost_usd if run else None,
            timing=FrameworkStructureTiming(
                first_stake_start=summary_row.first_stake_start,
                first_stake_end=summary_row.first_stake_end,
                conflict_peak_start=summary_row.conflict_peak_start,
                conflict_peak_end=summary_row.conflict_peak_end,
                reveal_start=summary_row.reveal_start,
                reveal_end=summary_row.reveal_end,
            ),
        )
    return FrameworkStructureDetail(
        video=FrameworkStructureVideoMeta(
            id=video.id,
            title=video.title,
            published_at=video.published_at,
            duration_seconds=video.duration_seconds,
            view_count=video.view_count,
            relative_performance=p.relative_performance if p else None,
            performance_bucket=p.performance_bucket if p else None,
        ),
        status=status,
        summary=summary_out,
        sections=sections_out,
    )


@router.get("/channels/{channel_id}/frameworks/jobs", response_model=list[TranscriptJobOut])
def frameworks_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
    limit: int = Query(default=40, le=200),
):
    require_channel(db, ctx.workspace_id, channel_id)
    jobs = list_analyze_jobs(db, channel_id, limit=limit)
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


@router.post("/channels/{channel_id}/frameworks/jobs/clear")
def frameworks_clear_jobs(
    channel_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    return {"cleared": clear_settled_analyze_jobs(db, channel.id)}


@router.post("/channels/{channel_id}/frameworks/analyze")
def frameworks_analyze(
    channel_id: str,
    body: FrameworkAnalyzeRequest,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    channel = require_channel(db, ctx.workspace_id, channel_id)
    stage = (body.stage or "structure").strip().lower()
    if stage not in {"chunks", "structure"}:
        raise HTTPException(400, "stage must be chunks or structure")
    if stage == "structure" and not get_settings().anthropic_api_key:
        raise HTTPException(400, "ANTHROPIC_API_KEY is not set")
    if body.mode == "cohort15":
        video_ids = cohort15_video_ids(db, channel.id)
    elif body.mode == "selected":
        video_ids = list(body.video_ids or [])
        if not video_ids:
            raise HTTPException(400, "video_ids required for mode=selected")
    else:
        raise HTTPException(400, "mode must be selected or cohort15")
    eligible_ids = {v.id for v in list_eligible_videos(db, channel.id)}
    video_ids = [vid for vid in video_ids if vid in eligible_ids]
    assert_can_enqueue_job(db, ctx.workspace_id)
    jobs = enqueue_for_videos(db, channel.id, video_ids, force=body.force, work=stage)
    return {
        "enqueued": len(jobs),
        "job_ids": [j.id for j in jobs],
        "video_ids": video_ids,
        "mode": body.mode,
        "stage": stage,
    }
