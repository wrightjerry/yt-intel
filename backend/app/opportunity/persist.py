"""Persist opportunity candidates (Phase 7A–7C)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.ingestion.persist import new_id
from app.models import (
    OpportunityCandidate,
    OpportunityEvidence,
    OpportunityScoreHistory,
    OpportunityWatchlist,
)
from app.opportunity.generate import build_candidates


def _score_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "demand": row.get("demand_score"),
        "performance": row.get("performance_score"),
        "supply": row.get("supply_score"),
        "saturation": row.get("saturation_risk"),
        "momentum": row.get("momentum_score"),
        "audience_gap": row.get("audience_gap_score"),
        "emerging": row.get("emerging_signal_score"),
        "novelty": row.get("novelty_score"),
        "framework_fit": row.get("framework_fit"),
        "packaging_fit": row.get("packaging_fit"),
        "evergreen": row.get("evergreen_score"),
        "timeliness": row.get("timeliness_score"),
        "opportunity": row.get("opportunity_score"),
        "confidence": row.get("confidence_score"),
    }


def _apply_row(opp: OpportunityCandidate, row: dict[str, Any], weight_profile: str) -> None:
    opp.title = row["title"]
    opp.primary_source_kind = row["primary_source_kind"]
    opp.primary_source_ref = row["primary_source_ref"]
    opp.gap_kinds = row.get("gap_kinds") or []
    opp.angle_text = row.get("angle_text")
    opp.demand_score = row.get("demand_score")
    opp.performance_score = row.get("performance_score")
    opp.supply_score = row.get("supply_score")
    opp.saturation_risk = row.get("saturation_risk")
    opp.momentum_score = row.get("momentum_score")
    opp.audience_gap_score = row.get("audience_gap_score")
    opp.emerging_signal_score = row.get("emerging_signal_score")
    opp.novelty_score = row.get("novelty_score")
    opp.framework_fit = row.get("framework_fit")
    opp.packaging_fit = row.get("packaging_fit")
    opp.evergreen_score = row.get("evergreen_score")
    opp.timeliness_score = row.get("timeliness_score")
    opp.opportunity_score = row.get("opportunity_score")
    opp.confidence_score = row.get("confidence_score")
    opp.weight_profile = row.get("weight_profile") or weight_profile
    opp.generality = row.get("generality")
    opp.channel_count = int(row.get("channel_count") or 0)
    opp.evidence_n = int(row.get("evidence_n") or 0)
    opp.negatives = row.get("negatives") or []
    opp.differentiation_notes = row.get("differentiation_notes") or []
    opp.components_json = row.get("components_json") or {}
    opp.taxonomy_version = row["taxonomy_version"]
    opp.scoring_version = row["scoring_version"]
    opp.calculated_at = row["calculated_at"]
    opp.family_id = row.get("family_id")
    opp.is_family_primary = bool(row.get("is_family_primary", True))
    opp.family_size = int(row.get("family_size") or 1)


def recompute_opportunities(
    db: Session,
    workspace_id: str,
    *,
    weight_profile: str = "balanced",
) -> dict[str, Any]:
    built = build_candidates(db, workspace_id, weight_profile=weight_profile)

    existing = (
        db.query(OpportunityCandidate)
        .filter(OpportunityCandidate.workspace_id == workspace_id)
        .all()
    )
    by_key = {e.canonical_key: e for e in existing}
    seen_keys: set[str] = set()
    created = 0
    updated = 0

    for row in built:
        evidence = row.pop("evidence", [])
        key = row["canonical_key"]
        seen_keys.add(key)
        opp = by_key.get(key)
        if opp is None:
            opp_id = new_id()
            opp = OpportunityCandidate(
                id=opp_id,
                workspace_id=workspace_id,
                canonical_key=key,
                title=row["title"],
                primary_source_kind=row["primary_source_kind"],
                primary_source_ref=row["primary_source_ref"],
                taxonomy_version=row["taxonomy_version"],
                scoring_version=row["scoring_version"],
                calculated_at=row["calculated_at"],
            )
            db.add(opp)
            created += 1
        else:
            opp_id = opp.id
            # Replace evidence for this opportunity
            db.query(OpportunityEvidence).filter(OpportunityEvidence.opportunity_id == opp_id).delete(
                synchronize_session=False
            )
            updated += 1

        _apply_row(opp, row, weight_profile)
        db.flush()

        for ev in evidence:
            db.add(
                OpportunityEvidence(
                    id=new_id(),
                    opportunity_id=opp_id,
                    kind=ev["kind"],
                    ref_id=ev.get("ref_id"),
                    label=ev.get("label"),
                    meta=ev.get("meta"),
                )
            )
        # Append-only history (never delete prior rows for this opportunity)
        db.add(
            OpportunityScoreHistory(
                id=new_id(),
                opportunity_id=opp_id,
                calculated_at=row["calculated_at"],
                scoring_version=row["scoring_version"],
                weight_profile=row.get("weight_profile") or weight_profile,
                scores=_score_payload(row),
            )
        )

    # Remove orphans (and their evidence / watch / history)
    orphan_ids = [e.id for e in existing if e.canonical_key not in seen_keys]
    if orphan_ids:
        db.query(OpportunityWatchlist).filter(
            OpportunityWatchlist.opportunity_id.in_(orphan_ids)
        ).delete(synchronize_session=False)
        db.query(OpportunityEvidence).filter(
            OpportunityEvidence.opportunity_id.in_(orphan_ids)
        ).delete(synchronize_session=False)
        db.query(OpportunityScoreHistory).filter(
            OpportunityScoreHistory.opportunity_id.in_(orphan_ids)
        ).delete(synchronize_session=False)
        db.query(OpportunityCandidate).filter(OpportunityCandidate.id.in_(orphan_ids)).delete(
            synchronize_session=False
        )

    db.commit()
    return {
        "created": created,
        "updated": updated,
        "removed": len(orphan_ids),
        "weight_profile": weight_profile,
    }
