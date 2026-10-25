"""Phase 8A production API — projects, research, claims, approve."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
import re
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.config import get_settings
from app.db.session import get_db
from app.models import (
    IngestionJob,
    ProductionClaim,
    ProductionProject,
    ProductionScriptRevision,
    ProductionSource,
)
from app.production.claim_backfill import enqueue_claim_backfill, reject_claim
from app.production.manual import create_project_from_topic
from app.production.pipeline import (
    RESEARCH_STAGE_LABELS,
    approve_for_script,
    create_project,
    disable_claim,
    enqueue_research,
)
from app.production.script import (
    approve_script_revision,
    enqueue_script_editorial_revise,
    enqueue_script_generation,
    get_latest_revision,
    list_revisions,
    patch_script_revision,
)
from app.production.voice import (
    approve_voice_run,
    enqueue_voice_generation,
    get_audio_asset,
    get_latest_voice_run,
    list_audio_assets,
    resolve_audio_path,
)
from app.schemas import JobOut

router = APIRouter(tags=["production"])


class CreateProjectIn(BaseModel):
    opportunity_id: str = Field(min_length=1)


class CreateFromTopicIn(BaseModel):
    title: str = Field(min_length=1)
    angle: str | None = None


class ProductionProjectOut(BaseModel):
    id: str
    workspace_id: str
    opportunity_candidate_id: str
    title_snapshot: str
    status: str
    current_stage: str
    research_status: str
    script_status: str = "pending"
    active_script_revision_id: str | None = None
    voice_status: str = "pending"
    active_voice_run_id: str | None = None
    freshness_status: str = "unchecked"
    freshness_report_json: dict = {}
    creative_brief_json: dict | None = None
    story_architecture_json: dict | None = None
    competitor_analysis_json: dict | None = None
    research_gaps_json: dict | None = None
    original_angle_text: str | None = None
    prompt_versions_json: dict = {}
    metadata_json: dict = {}
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class ProductionProjectListOut(BaseModel):
    items: list[ProductionProjectOut]
    total: int


class ScriptRevisionOut(BaseModel):
    id: str
    project_id: str
    revision_number: int
    status: str
    beats_json: list = []
    title_options_json: list = []
    thumbnail_concepts_json: list = []
    selected_title_index: int | None = None
    selected_thumb_index: int | None = None
    word_count: int = 0
    approx_duration_seconds: int = 0
    model: str | None = None
    prompt_versions_json: dict = {}
    script_pipeline_json: dict = {}
    duration_report: dict | None = None
    pipeline_summary: dict | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class ScriptEnqueueOut(BaseModel):
    job: JobOut
    project: ProductionProjectOut
    note: str


class ScriptProgressOut(BaseModel):
    script_status: str
    generating: bool = False
    progress: dict | None = None


class ScriptPatchIn(BaseModel):
    beats_json: list | None = None
    selected_title_index: int | None = None
    selected_thumb_index: int | None = None
    # Distinguish explicit null clear vs omitted
    clear_title_selection: bool = False
    clear_thumb_selection: bool = False


class ProductionSourceOut(BaseModel):
    id: str
    title: str
    canonical_url: str | None = None
    publisher: str | None = None
    source_type: str
    source_quality: str
    excerpt: str | None = None
    notes: str | None = None
    retrieved_at: datetime


class ProductionClaimOut(BaseModel):
    id: str
    claim_text: str
    claim_type: str
    status: str
    confidence: float | None = None
    script_usable: bool
    evidence_json: list = []
    contradicting_json: list = []
    sort_order: int
    freshness_class: str = "other"
    freshness_status: str = "unchecked"
    freshness_notes: str | None = None
    claim_family_id: str | None = None
    superseded_by_claim_id: str | None = None


class ResearchEnqueueOut(BaseModel):
    job: JobOut
    project: ProductionProjectOut
    note: str


class ResearchProgressOut(BaseModel):
    research_status: str
    freshness_status: str = "unchecked"
    running: bool = False
    progress: dict | None = None


def _project_out(p: ProductionProject) -> ProductionProjectOut:
    return ProductionProjectOut(
        id=p.id,
        workspace_id=p.workspace_id,
        opportunity_candidate_id=p.opportunity_candidate_id,
        title_snapshot=p.title_snapshot,
        status=p.status,
        current_stage=p.current_stage,
        research_status=p.research_status,
        script_status=getattr(p, "script_status", None) or "pending",
        active_script_revision_id=getattr(p, "active_script_revision_id", None),
        voice_status=getattr(p, "voice_status", None) or "pending",
        active_voice_run_id=getattr(p, "active_voice_run_id", None),
        freshness_status=getattr(p, "freshness_status", None) or "unchecked",
        freshness_report_json=getattr(p, "freshness_report_json", None) or {},
        creative_brief_json=p.creative_brief_json,
        story_architecture_json=p.story_architecture_json,
        competitor_analysis_json=p.competitor_analysis_json,
        research_gaps_json=p.research_gaps_json,
        original_angle_text=p.original_angle_text,
        prompt_versions_json=p.prompt_versions_json or {},
        metadata_json=p.metadata_json or {},
        error=p.error,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _revision_out(r: ProductionScriptRevision) -> ScriptRevisionOut:
    pipe = getattr(r, "script_pipeline_json", None) or {}
    return ScriptRevisionOut(
        id=r.id,
        project_id=r.project_id,
        revision_number=r.revision_number,
        status=r.status,
        beats_json=r.beats_json or [],
        title_options_json=r.title_options_json or [],
        thumbnail_concepts_json=r.thumbnail_concepts_json or [],
        selected_title_index=r.selected_title_index,
        selected_thumb_index=r.selected_thumb_index,
        word_count=r.word_count or 0,
        approx_duration_seconds=r.approx_duration_seconds or 0,
        model=r.model,
        prompt_versions_json=r.prompt_versions_json or {},
        script_pipeline_json=pipe if isinstance(pipe, dict) else {},
        duration_report=(pipe.get("duration") if isinstance(pipe, dict) else None),
        pipeline_summary=(pipe.get("summary") if isinstance(pipe, dict) else None),
        error=r.error,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _get_project(db: Session, workspace_id: str, project_id: str) -> ProductionProject:
    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.get("/production/status")
def production_status(ctx: WorkspaceContext = Depends(get_workspace_context)):
    settings = get_settings()
    return {
        "workspace_id": ctx.workspace_id,
        "openai_configured": bool(settings.openai_api_key.strip()),
        "model": settings.production_llm_model,
        "stage": "8c",
        "elevenlabs_configured": bool(
            settings.elevenlabs_api_key.strip() and settings.elevenlabs_voice_id.strip()
        ),
    }


@router.get("/production/projects", response_model=ProductionProjectListOut)
def list_projects(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    opportunity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    q = db.query(ProductionProject).filter(ProductionProject.workspace_id == ctx.workspace_id)
    if opportunity_id:
        q = q.filter(ProductionProject.opportunity_candidate_id == opportunity_id)
    total = q.count()
    rows = (
        q.order_by(ProductionProject.updated_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return ProductionProjectListOut(items=[_project_out(r) for r in rows], total=total)


@router.post("/production/projects", response_model=ProductionProjectOut)
def post_create_project(
    body: CreateProjectIn,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        project = create_project(db, ctx.workspace_id, body.opportunity_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _project_out(project)


@router.post("/production/projects/from-topic", response_model=ProductionProjectOut)
def post_create_project_from_topic(
    body: CreateFromTopicIn,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        project = create_project_from_topic(
            db, ctx.workspace_id, title=body.title, angle=body.angle
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _project_out(project)


@router.get("/production/projects/{project_id}", response_model=ProductionProjectOut)
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    return _project_out(_get_project(db, ctx.workspace_id, project_id))


@router.post("/production/projects/{project_id}/research", response_model=ResearchEnqueueOut)
def post_research(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise HTTPException(400, "OPENAI_API_KEY is not set")
    _get_project(db, ctx.workspace_id, project_id)
    assert_can_enqueue_job(db, ctx.workspace_id)
    try:
        job = enqueue_research(db, ctx.workspace_id, project_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    project = _get_project(db, ctx.workspace_id, project_id)
    return ResearchEnqueueOut(
        job=JobOut.model_validate(job),
        project=_project_out(project),
        note="Research job queued. Uses OpenAI gpt-4.1 plus Phase 1–7 context.",
    )


def _research_job_progress(db: Session, workspace_id: str, project_id: str) -> dict | None:
    job = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.input_ref == project_id,
            IngestionJob.job_type.in_(
                ("research_project", "revalidate_claims", "claim_backfill")
            ),
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .order_by(IngestionJob.created_at.desc())
        .first()
    )
    if not job:
        return None
    prog = dict(job.progress or {})
    prog["job_status"] = job.status
    prog["job_type"] = job.job_type
    stage = str(prog.get("stage") or "")
    if not prog.get("label"):
        if job.job_type == "revalidate_claims":
            prog["label"] = {
                "queued": "Queued claim revalidation…",
                "running": "Revalidating claim freshness…",
                "done": "Freshness check complete",
                "failed": "Freshness check failed",
            }.get(stage, stage or "Revalidating claims…")
        elif job.job_type == "claim_backfill":
            from app.production.claim_backfill import BACKFILL_STAGE_LABELS

            prog["label"] = BACKFILL_STAGE_LABELS.get(stage, stage or "Claim backfill…")
        else:
            prog["label"] = RESEARCH_STAGE_LABELS.get(stage, stage or "Research running…")
    return prog


@router.get(
    "/production/projects/{project_id}/research/progress",
    response_model=ResearchProgressOut,
)
def get_research_progress(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    project = _get_project(db, ctx.workspace_id, project_id)
    progress = _research_job_progress(db, ctx.workspace_id, project_id)
    meta = dict(project.metadata_json or {})
    backfill_running = meta.get("claim_backfill_status") == "running"
    # `research_status=pending` is the default for new projects — only treat as
    # running when a job exists, or status has moved past idle.
    running = bool(
        progress is not None
        or project.research_status == "running"
        or project.status == "researching"
        or getattr(project, "freshness_status", None) == "running"
        or backfill_running
    )
    return ResearchProgressOut(
        research_status=project.research_status,
        freshness_status=getattr(project, "freshness_status", None) or "unchecked",
        running=running,
        progress=progress,
    )


@router.get("/production/projects/{project_id}/sources", response_model=list[ProductionSourceOut])
def get_sources(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    rows = (
        db.query(ProductionSource)
        .filter(
            ProductionSource.project_id == project_id,
            ProductionSource.workspace_id == ctx.workspace_id,
        )
        .order_by(ProductionSource.created_at.asc())
        .all()
    )
    return [
        ProductionSourceOut(
            id=r.id,
            title=r.title,
            canonical_url=r.canonical_url,
            publisher=r.publisher,
            source_type=r.source_type,
            source_quality=r.source_quality,
            excerpt=r.excerpt,
            notes=r.notes,
            retrieved_at=r.retrieved_at,
        )
        for r in rows
    ]


def _claim_out(r: ProductionClaim) -> ProductionClaimOut:
    return ProductionClaimOut(
        id=r.id,
        claim_text=r.claim_text,
        claim_type=r.claim_type,
        status=r.status,
        confidence=r.confidence,
        script_usable=r.script_usable,
        evidence_json=r.evidence_json or [],
        contradicting_json=r.contradicting_json or [],
        sort_order=r.sort_order,
        freshness_class=getattr(r, "freshness_class", None) or "other",
        freshness_status=getattr(r, "freshness_status", None) or "unchecked",
        freshness_notes=getattr(r, "freshness_notes", None),
        claim_family_id=getattr(r, "claim_family_id", None),
        superseded_by_claim_id=getattr(r, "superseded_by_claim_id", None),
    )


@router.get("/production/projects/{project_id}/claims", response_model=list[ProductionClaimOut])
def get_claims(
    project_id: str,
    script_usable_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    q = db.query(ProductionClaim).filter(
        ProductionClaim.project_id == project_id,
        ProductionClaim.workspace_id == ctx.workspace_id,
    )
    if script_usable_only:
        q = q.filter(ProductionClaim.script_usable.is_(True))
    rows = q.order_by(ProductionClaim.sort_order.asc(), ProductionClaim.created_at.asc()).all()
    return [_claim_out(r) for r in rows]


@router.post(
    "/production/projects/{project_id}/claims/{claim_id}/disable",
    response_model=ProductionClaimOut,
)
def post_disable_claim(
    project_id: str,
    claim_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        claim = disable_claim(db, ctx.workspace_id, project_id, claim_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _claim_out(claim)


class ClaimRejectIn(BaseModel):
    reason: str | None = None


@router.post(
    "/production/projects/{project_id}/claims/{claim_id}/reject",
    response_model=ProductionClaimOut,
)
def post_reject_claim(
    project_id: str,
    claim_id: str,
    body: ClaimRejectIn | None = None,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Reject a claim permanently for script use (stays in ledger for provenance)."""
    try:
        claim = reject_claim(
            db,
            ctx.workspace_id,
            project_id,
            claim_id,
            reason=(body.reason if body else None),
        )
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _claim_out(claim)


class ClaimBackfillIn(BaseModel):
    research_notes: str = Field(..., min_length=12, max_length=8000)


class FreshnessEnqueueOut(BaseModel):
    job: JobOut
    project: ProductionProjectOut
    note: str


@router.post(
    "/production/projects/{project_id}/claims/research-request",
    response_model=FreshnessEnqueueOut,
)
def post_claim_research_request(
    project_id: str,
    body: ClaimBackfillIn,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Targeted Claim Ledger backfill — extract facts for editor questions from sources only."""
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise HTTPException(400, "OPENAI_API_KEY is not set")
    _get_project(db, ctx.workspace_id, project_id)
    try:
        job = enqueue_claim_backfill(
            db,
            ctx.workspace_id,
            project_id,
            research_notes=body.research_notes,
        )
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(404 if "not found" in msg.lower() else 400, msg) from exc
    project = _get_project(db, ctx.workspace_id, project_id)
    return FreshnessEnqueueOut(
        job=JobOut.model_validate(job),
        project=_project_out(project),
        note="Targeted claim research queued — answers only from retrieved sources.",
    )


@router.post(
    "/production/projects/{project_id}/revalidate-claims",
    response_model=FreshnessEnqueueOut,
)
def post_revalidate_claims(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    from app.production.freshness import enqueue_claim_revalidation

    _get_project(db, ctx.workspace_id, project_id)
    try:
        job = enqueue_claim_revalidation(db, ctx.workspace_id, project_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(404 if "not found" in msg.lower() else 400, msg) from exc
    project = _get_project(db, ctx.workspace_id, project_id)
    return FreshnessEnqueueOut(
        job=JobOut.model_validate(job),
        project=_project_out(project),
        note="Claim freshness revalidation queued.",
    )


@router.post("/production/projects/{project_id}/approve-script", response_model=ProductionProjectOut)
def post_approve_script(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """8A gate: Approve for Script (research → unlock 8B)."""
    try:
        project = approve_for_script(db, ctx.workspace_id, project_id)
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise HTTPException(404, msg) from exc
        raise HTTPException(400, msg) from exc
    return _project_out(project)


@router.post("/production/projects/{project_id}/script", response_model=ScriptEnqueueOut)
def post_generate_script(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise HTTPException(400, "OPENAI_API_KEY is not set")
    _get_project(db, ctx.workspace_id, project_id)
    try:
        job = enqueue_script_generation(db, ctx.workspace_id, project_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(code, msg) from exc
    project = _get_project(db, ctx.workspace_id, project_id)
    return ScriptEnqueueOut(
        job=JobOut.model_validate(job),
        project=_project_out(project),
        note="Long-form script pipeline queued (architect → beats → chapters → edits → QC).",
    )


class ScriptReviseIn(BaseModel):
    revision_notes: str
    base_revision_id: str | None = None


@router.post("/production/projects/{project_id}/script/revise", response_model=ScriptEnqueueOut)
def post_revise_script(
    project_id: str,
    body: ScriptReviseIn,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Surgical editorial revise of the current script using user notes (any topic)."""
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise HTTPException(400, "OPENAI_API_KEY is not set")
    _get_project(db, ctx.workspace_id, project_id)
    try:
        job = enqueue_script_editorial_revise(
            db,
            ctx.workspace_id,
            project_id,
            revision_notes=body.revision_notes,
            base_revision_id=body.base_revision_id,
        )
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(code, msg) from exc
    project = _get_project(db, ctx.workspace_id, project_id)
    return ScriptEnqueueOut(
        job=JobOut.model_validate(job),
        project=_project_out(project),
        note="Editorial revise queued — applies your notes surgically to the current script.",
    )


@router.get("/production/projects/{project_id}/script", response_model=ScriptRevisionOut | None)
def get_script(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    rev = get_latest_revision(db, ctx.workspace_id, project_id)
    return _revision_out(rev) if rev else None


def _script_job_progress(db: Session, workspace_id: str, project_id: str) -> dict | None:
    job = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.job_type.in_(("generate_script", "revise_script")),
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .order_by(IngestionJob.created_at.desc())
        .first()
    )
    if not job:
        return None
    prog = dict(job.progress or {})
    prog["job_status"] = job.status
    prog["job_type"] = job.job_type
    if not prog.get("label") and prog.get("stage"):
        if job.job_type == "revise_script":
            from app.production.script_revise import REVISE_STAGE_LABELS

            prog["label"] = REVISE_STAGE_LABELS.get(str(prog["stage"]), str(prog["stage"]))
        else:
            from app.production.script_pipeline import STAGE_LABELS

            prog["label"] = STAGE_LABELS.get(str(prog["stage"]), str(prog["stage"]))
    return prog


@router.get(
    "/production/projects/{project_id}/script/progress",
    response_model=ScriptProgressOut,
)
def get_script_progress(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    project = _get_project(db, ctx.workspace_id, project_id)
    progress = _script_job_progress(db, ctx.workspace_id, project_id)
    generating = bool(
        progress
        or getattr(project, "script_status", None) == "generating"
        or project.status == "scripting"
    )
    return ScriptProgressOut(
        script_status=getattr(project, "script_status", None) or "pending",
        generating=generating,
        progress=progress,
    )


@router.get(
    "/production/projects/{project_id}/script/revisions",
    response_model=list[ScriptRevisionOut],
)
def get_script_revisions(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    return [_revision_out(r) for r in list_revisions(db, ctx.workspace_id, project_id)]


@router.patch("/production/projects/{project_id}/script", response_model=ScriptRevisionOut)
def patch_script(
    project_id: str,
    body: ScriptPatchIn,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    set_title = body.clear_title_selection or body.selected_title_index is not None
    set_thumb = body.clear_thumb_selection or body.selected_thumb_index is not None
    title_idx = None if body.clear_title_selection else body.selected_title_index
    thumb_idx = None if body.clear_thumb_selection else body.selected_thumb_index
    # If only clearing, still set
    if body.clear_title_selection:
        set_title = True
        title_idx = None
    if body.clear_thumb_selection:
        set_thumb = True
        thumb_idx = None
    try:
        rev = patch_script_revision(
            db,
            ctx.workspace_id,
            project_id,
            beats=body.beats_json,
            selected_title_index=title_idx,
            selected_thumb_index=thumb_idx,
            set_title=set_title,
            set_thumb=set_thumb,
        )
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(code, msg) from exc
    return _revision_out(rev)


class YoutubeTagsIn(BaseModel):
    tags: list[str] = Field(default_factory=list)
    description: str | None = None


@router.post(
    "/production/projects/{project_id}/script/tags",
    response_model=ScriptRevisionOut,
)
def post_generate_tags(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Generate YouTube tags + description from opportunity/research/packaging context."""
    _get_project(db, ctx.workspace_id, project_id)
    from app.production.tags import generate_and_save_youtube_tags

    try:
        rev = generate_and_save_youtube_tags(db, ctx.workspace_id, project_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(404 if "not found" in msg.lower() or "No script" in msg else 400, msg) from exc
    return _revision_out(rev)


@router.put(
    "/production/projects/{project_id}/script/tags",
    response_model=ScriptRevisionOut,
)
def put_save_tags(
    project_id: str,
    body: YoutubeTagsIn,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    from app.production.tags import save_youtube_tags

    try:
        rev = save_youtube_tags(
            db,
            ctx.workspace_id,
            project_id,
            tags=body.tags,
            description=body.description,
        )
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(404 if "not found" in msg.lower() else 400, msg) from exc
    return _revision_out(rev)


@router.post(
    "/production/projects/{project_id}/script/approve",
    response_model=ProductionProjectOut,
)
def post_approve_script_package(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """8B gate: Approve Script (package → unlock 8C later)."""
    try:
        project = approve_script_revision(db, ctx.workspace_id, project_id)
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise HTTPException(404, msg) from exc
        raise HTTPException(400, msg) from exc
    return _project_out(project)


class VoiceAssetOut(BaseModel):
    id: str
    beat_id: str
    sort_order: int
    duration_ms: int
    byte_size: int
    narration_snapshot: str = ""
    audio_url: str


class VoiceRunOut(BaseModel):
    id: str
    project_id: str
    script_revision_id: str
    status: str
    voice_id: str
    model: str
    timeline_json: list = []
    total_duration_ms: int = 0
    assets: list[VoiceAssetOut] = []
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class VoiceEnqueueOut(BaseModel):
    job: JobOut
    project: ProductionProjectOut
    note: str


@router.post("/production/projects/{project_id}/voice", response_model=VoiceEnqueueOut)
def post_generate_voice(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    settings = get_settings()
    if not settings.elevenlabs_api_key.strip():
        raise HTTPException(400, "ELEVENLABS_API_KEY is not set")
    if not settings.elevenlabs_voice_id.strip():
        raise HTTPException(400, "ELEVENLABS_VOICE_ID is not set")
    _get_project(db, ctx.workspace_id, project_id)
    try:
        job = enqueue_voice_generation(db, ctx.workspace_id, project_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(code, msg) from exc
    project = _get_project(db, ctx.workspace_id, project_id)
    return VoiceEnqueueOut(
        job=JobOut.model_validate(job),
        project=_project_out(project),
        note="Voice generation queued (ElevenLabs per-beat audio).",
    )


@router.get("/production/projects/{project_id}/voice", response_model=VoiceRunOut | None)
def get_voice(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    run = get_latest_voice_run(db, ctx.workspace_id, project_id)
    if not run:
        return None
    assets = list_audio_assets(db, ctx.workspace_id, run.id)
    return VoiceRunOut(
        id=run.id,
        project_id=run.project_id,
        script_revision_id=run.script_revision_id,
        status=run.status,
        voice_id=run.voice_id,
        model=run.model,
        timeline_json=run.timeline_json or [],
        total_duration_ms=run.total_duration_ms or 0,
        assets=[
            VoiceAssetOut(
                id=a.id,
                beat_id=a.beat_id,
                sort_order=a.sort_order,
                duration_ms=a.duration_ms,
                byte_size=a.byte_size,
                narration_snapshot=a.narration_snapshot or "",
                audio_url=f"/api/production/projects/{project_id}/voice/audio/{a.id}",
            )
            for a in assets
        ],
        error=run.error,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


@router.get("/production/projects/{project_id}/voice/audio/{asset_id}")
def get_voice_audio(
    project_id: str,
    asset_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    _get_project(db, ctx.workspace_id, project_id)
    asset = get_audio_asset(db, ctx.workspace_id, project_id, asset_id)
    if not asset:
        raise HTTPException(404, "Audio asset not found")
    path = resolve_audio_path(asset)
    if not path.is_file():
        raise HTTPException(404, "Audio file missing on disk")
    return FileResponse(
        path,
        media_type=asset.content_type or "audio/mpeg",
        filename=path.name,
    )


@router.get("/production/projects/{project_id}/voice/download")
def download_voice_zip(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    """Download all per-beat voice clips as a single ZIP (ordered filenames)."""
    project = _get_project(db, ctx.workspace_id, project_id)
    run = get_latest_voice_run(db, ctx.workspace_id, project_id)
    if not run:
        raise HTTPException(404, "No voice run found")
    assets = list_audio_assets(db, ctx.workspace_id, run.id)
    if not assets:
        raise HTTPException(404, "No voice clips to download")

    buf = BytesIO()
    missing = 0
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for a in assets:
            path = resolve_audio_path(a)
            if not path.is_file():
                missing += 1
                continue
            beat = re.sub(r"[^\w\-]+", "_", str(a.beat_id or a.sort_order))[:40]
            name = f"{a.sort_order:03d}_beat-{beat}.mp3"
            zf.write(path, arcname=name)
        if missing and missing == len(assets):
            raise HTTPException(404, "Audio files missing on disk")
        readme = (
            f"yt-intel voice export\n"
            f"project: {project.title_snapshot}\n"
            f"voice_run: {run.id}\n"
            f"clips: {len(assets) - missing}\n"
            f"missing_on_disk: {missing}\n"
            f"model: {run.model}\n"
        )
        zf.writestr("_readme.txt", readme)

    data = buf.getvalue()
    safe = re.sub(r"[^\w\-]+", "-", (project.title_snapshot or "voice").lower()).strip("-")[:48]
    filename = f"{safe or 'voice'}-voice.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/production/projects/{project_id}/voice/approve",
    response_model=ProductionProjectOut,
)
def post_approve_voice(
    project_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        project = approve_voice_run(db, ctx.workspace_id, project_id)
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg.lower():
            raise HTTPException(404, msg) from exc
        raise HTTPException(400, msg) from exc
    return _project_out(project)


@router.get("/production/jobs", response_model=list[JobOut])
def list_production_jobs(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == ctx.workspace_id,
            IngestionJob.job_type.in_(
                (
                    "research_project",
                    "generate_script",
                    "revise_script",
                    "generate_voice",
                    "revalidate_claims",
                    "claim_backfill",
                )
            ),
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(40)
        .all()
    )
    return [JobOut.model_validate(j) for j in rows]
