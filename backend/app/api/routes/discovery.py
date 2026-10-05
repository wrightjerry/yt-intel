"""Discovery API — Run Discovery + list candidates (Phase 7 expansion)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.discovery.constants import CONTENT_TYPES, SOURCE_KINDS, STATUS_ACTIVE, STATUS_REJECTED
from app.discovery.pipeline import enqueue_discovery, list_discovery_candidates, provider_status
from app.models import DiscoveryCandidate, IngestionJob
from app.schemas import JobOut

router = APIRouter(tags=["discovery"])


class DiscoveryEvidenceOut(BaseModel):
    kind: str | None = None
    provider: str | None = None
    title: str | None = None
    url: str | None = None
    publisher: str | None = None
    published_at: str | None = None
    external_id: str | None = None
    query: str | None = None


class DiscoveryCandidateOut(BaseModel):
    id: str
    source_kind: str
    title: str
    topic: str | None = None
    angle: str | None = None
    summary: str | None = None
    why_now: str | None = None
    economic_mechanism: str | None = None
    content_type: str
    evidence: list[DiscoveryEvidenceOut] = []
    trend: dict | None = None
    published_at: datetime | None = None
    discovered_at: datetime
    relevance_score: float | None = None
    novelty_score: float | None = None
    status: str
    phase7_status: str = "pending_recompute"


class DiscoveryListOut(BaseModel):
    items: list[DiscoveryCandidateOut]
    total: int
    providers: dict
    note: str


class DiscoveryRunOut(BaseModel):
    job: JobOut
    providers: dict
    note: str


class DiscoveryRunIn(BaseModel):
    include_dataforseo: bool = False


def _phase7_status(dc: DiscoveryCandidate) -> str:
    if dc.status == STATUS_REJECTED:
        return "rejected"
    return "active_discovery"


def _candidate_out(dc: DiscoveryCandidate) -> DiscoveryCandidateOut:
    evidence_raw = dc.evidence_json or []
    evidence = []
    for ev in evidence_raw:
        if not isinstance(ev, dict):
            continue
        evidence.append(
            DiscoveryEvidenceOut(
                kind=ev.get("kind"),
                provider=ev.get("provider"),
                title=ev.get("title"),
                url=ev.get("url"),
                publisher=ev.get("publisher"),
                published_at=ev.get("published_at"),
                external_id=ev.get("external_id"),
                query=ev.get("query"),
            )
        )
    return DiscoveryCandidateOut(
        id=dc.id,
        source_kind=dc.source_kind,
        title=dc.title,
        topic=dc.topic,
        angle=dc.angle,
        summary=dc.summary,
        why_now=dc.why_now,
        economic_mechanism=dc.economic_mechanism,
        content_type=dc.content_type,
        evidence=evidence,
        trend=dc.trend_json,
        published_at=dc.published_at,
        discovered_at=dc.discovered_at,
        relevance_score=dc.relevance_score,
        novelty_score=dc.novelty_score,
        status=dc.status,
        phase7_status=_phase7_status(dc),
    )


@router.get("/discovery/status")
def discovery_status(
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    return {
        "workspace_id": ctx.workspace_id,
        "providers": provider_status(),
        "note": "DataForSEO is optional. YouTube search uses the existing Data API key.",
    }


@router.post("/discovery/run", response_model=DiscoveryRunOut)
def run_discovery(
    body: DiscoveryRunIn = DiscoveryRunIn(),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    assert_can_enqueue_job(db, ctx.workspace_id)
    # Avoid stacking identical queued runs
    existing = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == ctx.workspace_id,
            IngestionJob.job_type == "run_discovery",
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return DiscoveryRunOut(
            job=JobOut.model_validate(existing),
            providers=provider_status(),
            note="Discovery already in progress.",
        )
    include_dfs = bool(body.include_dataforseo)
    job = enqueue_discovery(db, ctx.workspace_id, include_dataforseo=include_dfs)
    if include_dfs:
        note = (
            "Discovery job queued. Uses YouTube search.list plus DataForSEO when configured. "
            "This run replaces the previous candidate list. "
            "Recompute Opportunities afterward to fold candidates into Phase 7."
        )
    else:
        note = (
            "Discovery job queued (YouTube only — DataForSEO off for this run). "
            "This run replaces the previous candidate list. "
            "Recompute Opportunities afterward to fold candidates into Phase 7."
        )
    return DiscoveryRunOut(
        job=JobOut.model_validate(job),
        providers=provider_status(),
        note=note,
    )


@router.get("/discovery/candidates", response_model=DiscoveryListOut)
def get_discovery_candidates(
    content_type: str | None = Query(default=None),
    source_kind: str | None = Query(default=None),
    status: str = Query(default=STATUS_ACTIVE),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if content_type and content_type not in CONTENT_TYPES and content_type != "all":
        raise HTTPException(400, f"invalid content_type: {content_type}")
    if source_kind and source_kind not in SOURCE_KINDS and source_kind != "all":
        raise HTTPException(400, f"invalid source_kind: {source_kind}")
    ct = None if not content_type or content_type == "all" else content_type
    sk = None if not source_kind or source_kind == "all" else source_kind
    rows, total = list_discovery_candidates(
        db,
        ctx.workspace_id,
        content_type=ct,
        source_kind=sk,
        status=status,
        limit=limit,
        offset=offset,
    )
    return DiscoveryListOut(
        items=[_candidate_out(r) for r in rows],
        total=total,
        providers=provider_status(),
        note=(
            "Discovery candidates are story inputs for Phase 7. "
            "Each Run Discovery replaces the previous list with that run’s results. "
            "Run Opportunities → Recompute to score them. Not a publish order."
        ),
    )


@router.get("/discovery/candidates/{candidate_id}", response_model=DiscoveryCandidateOut)
def get_discovery_candidate(
    candidate_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    row = (
        db.query(DiscoveryCandidate)
        .filter(
            DiscoveryCandidate.id == candidate_id,
            DiscoveryCandidate.workspace_id == ctx.workspace_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(404, "Discovery candidate not found")
    return _candidate_out(row)


@router.post("/discovery/candidates/{candidate_id}/reject", response_model=DiscoveryCandidateOut)
def reject_discovery_candidate(
    candidate_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    row = (
        db.query(DiscoveryCandidate)
        .filter(
            DiscoveryCandidate.id == candidate_id,
            DiscoveryCandidate.workspace_id == ctx.workspace_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(404, "Discovery candidate not found")
    row.status = STATUS_REJECTED
    db.commit()
    db.refresh(row)
    return _candidate_out(row)


@router.get("/discovery/jobs", response_model=list[JobOut])
def list_discovery_jobs(
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == ctx.workspace_id,
            IngestionJob.job_type == "run_discovery",
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(limit)
        .all()
    )
    return [JobOut.model_validate(r) for r in rows]
