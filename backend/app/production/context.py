"""Pack Phase 1–7 + Discovery context for a production research run."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    DiscoveryCandidate,
    OpportunityCandidate,
    OpportunityEvidence,
    ProductionProject,
    Video,
)
from app.market.join import _workspace_channels
from app.production.manual import project_manual_angle


def pack_manual_context(
    db: Session,
    workspace_id: str,
    project: ProductionProject,
    opportunity: OpportunityCandidate,
) -> dict[str, Any]:
    """Context for manual-topic research — no tracked-channel competitor titles."""
    angle = project_manual_angle(project, opportunity)
    return {
        "opportunity": {
            "id": opportunity.id,
            "title": opportunity.title or project.title_snapshot,
            "angle_text": angle,
            "primary_source_kind": opportunity.primary_source_kind,
            "gap_kinds": list(opportunity.gap_kinds or []),
            "differentiation_notes": list(opportunity.differentiation_notes or []),
            "negatives": list(opportunity.negatives or []),
            "components_json": opportunity.components_json or {},
            "opportunity_score": None,
            "confidence_score": None,
        },
        "evidence": [],
        "discovery": [],
        "recent_competitor_titles": [],
        "topic_competitor_titles": [],
        "channel_count": 0,
        "entry": "manual",
        "search_queries": [],
    }


def pack_opportunity_context(db: Session, workspace_id: str, opportunity_id: str) -> dict[str, Any]:
    opp = (
        db.query(OpportunityCandidate)
        .filter(
            OpportunityCandidate.id == opportunity_id,
            OpportunityCandidate.workspace_id == workspace_id,
        )
        .first()
    )
    if not opp:
        raise ValueError("Opportunity not found in workspace")

    evidence = (
        db.query(OpportunityEvidence)
        .filter(OpportunityEvidence.opportunity_id == opp.id)
        .all()
    )
    evidence_rows = [
        {
            "kind": e.kind,
            "ref_id": e.ref_id,
            "label": e.label,
            "meta": e.meta or {},
        }
        for e in evidence
    ]

    discovery_bits: list[dict[str, Any]] = []
    if opp.primary_source_kind in {"external_youtube", "dataforseo", "mixed"}:
        dc = (
            db.query(DiscoveryCandidate)
            .filter(
                DiscoveryCandidate.workspace_id == workspace_id,
                DiscoveryCandidate.id == opp.primary_source_ref,
            )
            .first()
        )
        if dc:
            discovery_bits.append(
                {
                    "id": dc.id,
                    "title": dc.title,
                    "why_now": dc.why_now,
                    "summary": dc.summary,
                    "source_kind": dc.source_kind,
                    "evidence": (dc.evidence_json or [])[:8],
                }
            )

    channels = _workspace_channels(db, workspace_id)
    recent_titles: list[str] = []
    if channels:
        rows = (
            db.query(Video.title)
            .filter(Video.channel_id.in_([c.id for c in channels]))
            .order_by(Video.published_at.desc().nullslast())
            .limit(40)
            .all()
        )
        recent_titles = [r[0] for r in rows if r[0]]

    return {
        "opportunity": {
            "id": opp.id,
            "title": opp.title,
            "angle_text": opp.angle_text,
            "primary_source_kind": opp.primary_source_kind,
            "gap_kinds": list(opp.gap_kinds or []),
            "differentiation_notes": list(opp.differentiation_notes or []),
            "negatives": list(opp.negatives or []),
            "components_json": opp.components_json or {},
            "opportunity_score": opp.opportunity_score,
            "confidence_score": opp.confidence_score,
        },
        "evidence": evidence_rows,
        "discovery": discovery_bits,
        "recent_competitor_titles": recent_titles[:40],
        "channel_count": len(channels),
    }
