"""Phase 7 Opportunities API — ranked candidates from Market signals."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.ingestion.persist import new_id
from app.models import (
    OpportunityCandidate,
    OpportunityEvidence,
    OpportunityScoreHistory,
    OpportunityWatchlist,
)
from app.opportunity.constants import DEFAULT_WEIGHT_PROFILE, SCORING_VERSION, WEIGHT_PROFILES
from app.opportunity.persist import recompute_opportunities
from app.opportunity.scoring import combine_opportunity_score, components_from_candidate_row
from app.market.constants import TAXONOMY_VERSION
from app.production.constants import SOURCE_KIND_MANUAL
from app.schemas import (
    OpportunityDetailOut,
    OpportunityEvidenceOut,
    OpportunityHistoryOut,
    OpportunityListOut,
    OpportunityMapOut,
    OpportunityMapPointOut,
    OpportunityRecomputeOut,
    OpportunityRowOut,
    OpportunityWatchBody,
    OpportunityWatchOut,
)

router = APIRouter(tags=["opportunities"])

NOTE = (
    "Research suggestions from this workspace's evidence — not a publish order. "
    "Association, not causation. Weight profiles re-rank stored components; they do not invent facts. "
    "Families collapse near-duplicates. No LLM scores in Phase 7C."
)


def _row_out(
    c: OpportunityCandidate,
    *,
    opportunity_score: float | None | object = ...,
    weight_profile: str | None = None,
    watched: bool = False,
) -> OpportunityRowOut:
    opp = c.opportunity_score if opportunity_score is ... else opportunity_score  # type: ignore[assignment]
    return OpportunityRowOut(
        id=c.id,
        title=c.title,
        primary_source_kind=c.primary_source_kind,
        primary_source_ref=c.primary_source_ref,
        gap_kinds=list(c.gap_kinds or []),
        angle_text=c.angle_text,
        demand_score=c.demand_score,
        performance_score=c.performance_score,
        supply_score=c.supply_score,
        saturation_risk=c.saturation_risk,
        momentum_score=c.momentum_score,
        audience_gap_score=c.audience_gap_score,
        emerging_signal_score=c.emerging_signal_score,
        novelty_score=c.novelty_score,
        framework_fit=c.framework_fit,
        packaging_fit=c.packaging_fit,
        evergreen_score=c.evergreen_score,
        timeliness_score=c.timeliness_score,
        opportunity_score=opp,  # type: ignore[arg-type]
        confidence_score=c.confidence_score,
        weight_profile=weight_profile or c.weight_profile,
        generality=c.generality,
        channel_count=c.channel_count,
        evidence_n=c.evidence_n,
        negatives=list(c.negatives or []),
        differentiation_notes=list(c.differentiation_notes or []),
        family_id=c.family_id,
        is_family_primary=bool(c.is_family_primary),
        family_size=int(c.family_size or 1),
        watched=watched,
        taxonomy_version=c.taxonomy_version,
        scoring_version=c.scoring_version,
        calculated_at=c.calculated_at,
    )


def _reranked_score(c: OpportunityCandidate, profile: str) -> float | None:
    return combine_opportunity_score(components_from_candidate_row(c), profile=profile)


def _watched_ids(db: Session, workspace_id: str) -> set[str]:
    rows = (
        db.query(OpportunityWatchlist.opportunity_id)
        .filter(OpportunityWatchlist.workspace_id == workspace_id)
        .all()
    )
    return {r[0] for r in rows}


@router.get("/opportunities", response_model=OpportunityListOut)
def list_opportunities(
    weight_profile: str = Query(default=DEFAULT_WEIGHT_PROFILE),
    min_confidence: float | None = Query(default=None, ge=0, le=100),
    gap_kind: str | None = Query(default=None),
    generality: str | None = Query(default=None),
    include_family_members: bool = Query(default=False),
    watched_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if weight_profile not in WEIGHT_PROFILES:
        raise HTTPException(400, f"invalid weight_profile: {weight_profile}")
    q = db.query(OpportunityCandidate).filter(
        OpportunityCandidate.workspace_id == ctx.workspace_id,
        OpportunityCandidate.primary_source_kind != SOURCE_KIND_MANUAL,
    )
    if min_confidence is not None:
        q = q.filter(OpportunityCandidate.confidence_score >= min_confidence)
    if generality:
        q = q.filter(OpportunityCandidate.generality == generality)
    if gap_kind:
        q = q.filter(OpportunityCandidate.gap_kinds.contains([gap_kind]))
    if not include_family_members:
        q = q.filter(OpportunityCandidate.is_family_primary.is_(True))

    watched = _watched_ids(db, ctx.workspace_id)
    rows = q.all()
    if watched_only:
        rows = [r for r in rows if r.id in watched]

    ranked: list[tuple[OpportunityCandidate, float | None]] = [
        (r, _reranked_score(r, weight_profile)) for r in rows
    ]
    ranked.sort(
        key=lambda pair: (
            pair[1] is not None,
            pair[1] or 0.0,
            pair[0].confidence_score or 0.0,
        ),
        reverse=True,
    )
    total = len(ranked)
    page = ranked[offset : offset + limit]
    return OpportunityListOut(
        items=[
            _row_out(r, opportunity_score=opp, weight_profile=weight_profile, watched=r.id in watched)
            for r, opp in page
        ],
        total=total,
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        weight_profile=weight_profile,
        note=NOTE,
    )


@router.get("/opportunities/map", response_model=OpportunityMapOut)
def opportunities_map(
    weight_profile: str = Query(default=DEFAULT_WEIGHT_PROFILE),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if weight_profile not in WEIGHT_PROFILES:
        raise HTTPException(400, f"invalid weight_profile: {weight_profile}")
    rows = (
        db.query(OpportunityCandidate)
        .filter(
            OpportunityCandidate.workspace_id == ctx.workspace_id,
            OpportunityCandidate.is_family_primary.is_(True),
        )
        .all()
    )
    ranked = [(r, _reranked_score(r, weight_profile)) for r in rows]
    ranked.sort(key=lambda pair: (pair[1] is not None, pair[1] or 0.0), reverse=True)
    points = [
        OpportunityMapPointOut(
            id=r.id,
            title=r.title,
            demand=r.demand_score,
            supply=r.supply_score,
            opportunity_score=opp,
            confidence_score=r.confidence_score,
            gap_kinds=list(r.gap_kinds or []),
        )
        for r, opp in ranked[:200]
    ]
    return OpportunityMapOut(
        points=points,
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        note=NOTE,
    )


@router.get("/opportunities/{opportunity_id}", response_model=OpportunityDetailOut)
def get_opportunity(
    opportunity_id: str,
    weight_profile: str = Query(default=DEFAULT_WEIGHT_PROFILE),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if weight_profile not in WEIGHT_PROFILES:
        raise HTTPException(400, f"invalid weight_profile: {weight_profile}")
    c = (
        db.query(OpportunityCandidate)
        .filter(
            OpportunityCandidate.id == opportunity_id,
            OpportunityCandidate.workspace_id == ctx.workspace_id,
        )
        .one_or_none()
    )
    if not c:
        raise HTTPException(404, "opportunity not found")
    watched = (
        db.query(OpportunityWatchlist)
        .filter(
            OpportunityWatchlist.workspace_id == ctx.workspace_id,
            OpportunityWatchlist.opportunity_id == c.id,
        )
        .first()
        is not None
    )
    evidence = (
        db.query(OpportunityEvidence)
        .filter(OpportunityEvidence.opportunity_id == c.id)
        .order_by(OpportunityEvidence.created_at.asc())
        .all()
    )
    history = (
        db.query(OpportunityScoreHistory)
        .filter(OpportunityScoreHistory.opportunity_id == c.id)
        .order_by(OpportunityScoreHistory.calculated_at.desc())
        .limit(20)
        .all()
    )
    members: list[OpportunityRowOut] = []
    if c.family_id:
        fam_rows = (
            db.query(OpportunityCandidate)
            .filter(
                OpportunityCandidate.workspace_id == ctx.workspace_id,
                OpportunityCandidate.family_id == c.family_id,
                OpportunityCandidate.id != c.id,
            )
            .all()
        )
        members = [
            _row_out(
                m,
                opportunity_score=_reranked_score(m, weight_profile),
                weight_profile=weight_profile,
            )
            for m in fam_rows
        ]
        members.sort(key=lambda m: m.opportunity_score or 0, reverse=True)

    opp = _reranked_score(c, weight_profile)
    return OpportunityDetailOut(
        **_row_out(c, opportunity_score=opp, weight_profile=weight_profile, watched=watched).model_dump(),
        components_json=c.components_json or {},
        evidence=[
            OpportunityEvidenceOut(
                id=e.id,
                kind=e.kind,
                ref_id=e.ref_id,
                label=e.label,
                meta=e.meta,
            )
            for e in evidence
        ],
        history=[
            OpportunityHistoryOut(
                id=h.id,
                calculated_at=h.calculated_at,
                scoring_version=h.scoring_version,
                weight_profile=h.weight_profile,
                scores=h.scores or {},
            )
            for h in history
        ],
        family_members=members,
    )


@router.put("/opportunities/{opportunity_id}/watch", response_model=OpportunityWatchOut)
def put_watch(
    opportunity_id: str,
    body: OpportunityWatchBody,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    c = (
        db.query(OpportunityCandidate)
        .filter(
            OpportunityCandidate.id == opportunity_id,
            OpportunityCandidate.workspace_id == ctx.workspace_id,
        )
        .one_or_none()
    )
    if not c:
        raise HTTPException(404, "opportunity not found")
    existing = (
        db.query(OpportunityWatchlist)
        .filter(
            OpportunityWatchlist.workspace_id == ctx.workspace_id,
            OpportunityWatchlist.opportunity_id == opportunity_id,
        )
        .one_or_none()
    )
    if body.watched and existing is None:
        db.add(
            OpportunityWatchlist(
                id=new_id(),
                workspace_id=ctx.workspace_id,
                opportunity_id=opportunity_id,
            )
        )
        db.commit()
    elif not body.watched and existing is not None:
        db.delete(existing)
        db.commit()
    return OpportunityWatchOut(opportunity_id=opportunity_id, watched=body.watched)


@router.post("/opportunities/recompute", response_model=OpportunityRecomputeOut)
def recompute(
    weight_profile: str = Query(default=DEFAULT_WEIGHT_PROFILE),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if weight_profile not in WEIGHT_PROFILES:
        raise HTTPException(400, f"invalid weight_profile: {weight_profile}")
    result = recompute_opportunities(db, ctx.workspace_id, weight_profile=weight_profile)
    return OpportunityRecomputeOut(
        created=int(result["created"]),
        updated=int(result.get("updated") or 0),
        removed=int(result.get("removed") or 0),
        weight_profile=result["weight_profile"],
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        note=NOTE,
    )
