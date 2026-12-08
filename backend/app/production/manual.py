"""Manual topic → production entry (additive to opportunity path)."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.ingestion.persist import new_id
from app.models import OpportunityCandidate, ProductionProject
from app.production.constants import (
    MANUAL_MAX_QUERIES,
    MANUAL_SCORING_VERSION,
    MANUAL_TAXONOMY_VERSION,
    MANUAL_TITLE_MIN_LEN,
    PROMPT_MANUAL_QUERY_PLAN,
    PROJECT_STATUS_DRAFT,
    RESEARCH_PENDING,
    SOURCE_KIND_MANUAL,
)
from app.production.openai_client import OpenAIClient, parse_json_object


def fallback_manual_search_queries(title: str, angle: str | None) -> list[str]:
    """Deterministic query plan when LLM is unavailable."""
    t = (title or "").strip()
    a = (angle or "").strip()
    out: list[str] = []
    if t:
        out.append(t)
    if a:
        # First meaningful chunk of angle (avoid dumping the whole paragraph as one query)
        chunk = re.split(r"[.;\n]", a)[0].strip()
        if chunk and chunk.lower() not in t.lower():
            out.append(f"{t} {chunk}"[:180])
        for token in ("statistics", "data", "psychology", "research"):
            if token in a.lower() and f"{t} {token}" not in out:
                out.append(f"{t} {token}")
                break
        else:
            if f"{t} statistics" not in out:
                out.append(f"{t} statistics")
    else:
        out.append(f"{t} statistics")
        out.append(f"{t} explained")
    # Dedupe preserve order
    seen: set[str] = set()
    unique: list[str] = []
    for q in out:
        key = q.lower()
        if key in seen or not q.strip():
            continue
        seen.add(key)
        unique.append(q.strip())
    return unique[:MANUAL_MAX_QUERIES]


def derive_manual_search_queries(
    client: OpenAIClient,
    *,
    model: str,
    title: str,
    angle: str | None,
) -> list[str]:
    """LLM query plan with deterministic fallback."""
    fallback = fallback_manual_search_queries(title, angle)
    try:
        system = (
            "You plan web/news search queries for documentary research. "
            "Return JSON {\"queries\":[string,...]} with 3-5 specific search queries. "
            "Cover the core topic, the stated angle, and at least one data/statistics angle. "
            "No commentary."
        )
        user = json.dumps(
            {
                "prompt_version": PROMPT_MANUAL_QUERY_PLAN,
                "title": title,
                "angle": angle or "",
            },
            ensure_ascii=False,
        )
        text, _ = client.complete_json(system=system, user=user, model=model)
        data = parse_json_object(text)
        raw = data.get("queries") or []
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, str):
                continue
            q = item.strip()
            if len(q) < 4:
                continue
            key = q.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(q)
            if len(cleaned) >= MANUAL_MAX_QUERIES:
                break
        if len(cleaned) >= 2:
            return cleaned
    except Exception:
        pass
    return fallback


def _canonical_key(title: str, angle: str | None, *, salt: str = "") -> str:
    raw = f"manual|{(title or '').strip().lower()}|{(angle or '').strip().lower()}|{salt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def create_project_from_topic(
    db: Session,
    workspace_id: str,
    *,
    title: str,
    angle: str | None = None,
) -> ProductionProject:
    """Create a thin manual OpportunityCandidate + ProductionProject."""
    title_clean = (title or "").strip()
    if len(title_clean) < MANUAL_TITLE_MIN_LEN:
        raise ValueError(f"title must be at least {MANUAL_TITLE_MIN_LEN} characters")
    angle_clean = (angle or "").strip() or None
    angle_meta = (angle or "").strip()

    opp_id = new_id()
    now = datetime.now(timezone.utc)
    # Salt with opportunity id so repeat titles never collide on canonical_key.
    opp = OpportunityCandidate(
        id=opp_id,
        workspace_id=workspace_id,
        canonical_key=_canonical_key(title_clean, angle_clean, salt=opp_id),
        title=title_clean,
        primary_source_kind=SOURCE_KIND_MANUAL,
        primary_source_ref=f"manual:{opp_id}",
        gap_kinds=[],
        angle_text=angle_clean,
        weight_profile="balanced",
        channel_count=0,
        evidence_n=0,
        negatives=[],
        differentiation_notes=[],
        components_json={"entry": "manual"},
        taxonomy_version=MANUAL_TAXONOMY_VERSION,
        scoring_version=MANUAL_SCORING_VERSION,
        calculated_at=now,
        is_family_primary=True,
        family_size=1,
    )
    db.add(opp)
    db.flush()

    project = ProductionProject(
        id=new_id(),
        workspace_id=workspace_id,
        opportunity_candidate_id=opp.id,
        title_snapshot=title_clean,
        status=PROJECT_STATUS_DRAFT,
        current_stage="8a",
        research_status=RESEARCH_PENDING,
        prompt_versions_json={},
        metadata_json={"entry": "manual", "manual_angle": angle_meta},
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def is_manual_project(project: ProductionProject, opportunity: OpportunityCandidate | None = None) -> bool:
    meta = project.metadata_json or {}
    if meta.get("entry") == "manual":
        return True
    if opportunity is not None and opportunity.primary_source_kind == SOURCE_KIND_MANUAL:
        return True
    return False


def project_manual_angle(project: ProductionProject, opportunity: OpportunityCandidate | None = None) -> str | None:
    meta = project.metadata_json or {}
    angle = (meta.get("manual_angle") or "").strip()
    if angle:
        return angle
    if opportunity and opportunity.angle_text:
        return opportunity.angle_text.strip() or None
    return None
