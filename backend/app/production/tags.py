"""YouTube publish tags — compile from opportunity + 8A research + packaging."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ProductionClaim, ProductionProject, ProductionScriptRevision
from app.production.context import pack_opportunity_context
from app.production.openai_client import OpenAIClient, parse_json_object
from app.production.script import get_latest_revision

PROMPT_YOUTUBE_TAGS = "production_youtube_tags_v1"


def _selected_title(rev: ProductionScriptRevision) -> str | None:
    titles = rev.title_options_json or []
    idx = rev.selected_title_index
    if idx is None or not isinstance(titles, list):
        return None
    if idx < 0 or idx >= len(titles):
        return None
    row = titles[idx]
    if isinstance(row, dict):
        return (row.get("title") or "").strip() or None
    return str(row).strip() or None


def generate_and_save_youtube_tags(
    db: Session, workspace_id: str, project_id: str
) -> ProductionScriptRevision:
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise RuntimeError("OPENAI_API_KEY is not set")

    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise ValueError("Project not found")

    rev = get_latest_revision(db, workspace_id, project_id)
    if not rev:
        raise ValueError("No script revision — generate a script first")

    claims = (
        db.query(ProductionClaim)
        .filter(
            ProductionClaim.project_id == project_id,
            ProductionClaim.script_usable.is_(True),
        )
        .order_by(ProductionClaim.sort_order.asc())
        .limit(20)
        .all()
    )
    ctx = pack_opportunity_context(db, workspace_id, project.opportunity_candidate_id)
    brief = project.creative_brief_json or {}
    competitor = project.competitor_analysis_json or {}

    system = (
        "You create YouTube SEO tags and a short description for a documentary-style video. "
        "Topic varies by project. Use ONLY the provided opportunity/research/packaging context — "
        "do not invent unrelated niches.\n"
        "Return JSON: {\n"
        '  "tags": [string, ...],  // 18-28 tags, most specific first; include primary phrase + variants\n'
        '  "description": string   // 2-4 short paragraphs + soft CTA; no fake links\n'
        "}\n"
        "Rules: prefer searchable phrases people type; mix broad + specific; no hashtag punctuation; "
        "no duplicate near-identical tags; keep each tag under 60 characters."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_YOUTUBE_TAGS,
            "project_title": project.title_snapshot,
            "selected_title": _selected_title(rev),
            "title_options": (rev.title_options_json or [])[:5],
            "original_angle": project.original_angle_text,
            "brief": {
                "central_question": brief.get("central_question"),
                "viewer_promise": brief.get("viewer_promise"),
                "core_thesis": brief.get("core_thesis"),
                "original_angle": brief.get("original_angle"),
            },
            "audience_asks": (competitor.get("audience_asks") or [])[:8],
            "research_gaps": (competitor.get("research_gaps") or competitor.get("gaps") or [])[:6],
            "claim_phrases": [c.claim_text[:120] for c in claims[:12]],
            "opportunity_context": {
                "title": (ctx.get("opportunity") or {}).get("title"),
                "angle": (ctx.get("opportunity") or {}).get("angle_text"),
                "gap_kinds": (ctx.get("opportunity") or {}).get("gap_kinds"),
                "differentiation_notes": (ctx.get("opportunity") or {}).get("differentiation_notes"),
                "evidence": (ctx.get("evidence") or [])[:10],
                "discovery": (ctx.get("discovery") or [])[:6],
                "recent_competitor_titles": (ctx.get("recent_competitor_titles") or [])[:12],
            },
        },
        ensure_ascii=False,
        default=str,
    )

    client = OpenAIClient(settings=settings)
    try:
        text, _ = client.complete_json(
            system=system, user=user, model=settings.production_llm_model
        )
        data = parse_json_object(text)
    finally:
        client.close()

    tags_raw = data.get("tags") or []
    tags: list[str] = []
    seen: set[str] = set()
    for t in tags_raw:
        s = str(t).strip().lstrip("#")
        if not s or len(s) > 60:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(s)
        if len(tags) >= 30:
            break
    if not tags:
        # Fallback: project title + selected title words
        base = (_selected_title(rev) or project.title_snapshot or "").strip()
        if base:
            tags = [base[:60]]

    description = str(data.get("description") or "").strip()[:4000]
    pipe = dict(rev.script_pipeline_json or {})
    pipe["youtube"] = {
        "tags": tags,
        "description": description,
        "prompt_version": PROMPT_YOUTUBE_TAGS,
        "generated_from_revision": rev.revision_number,
    }
    rev.script_pipeline_json = pipe
    db.commit()
    db.refresh(rev)
    return rev


def save_youtube_tags(
    db: Session,
    workspace_id: str,
    project_id: str,
    *,
    tags: list[str],
    description: str | None = None,
) -> ProductionScriptRevision:
    rev = get_latest_revision(db, workspace_id, project_id)
    if not rev:
        raise ValueError("No script revision found")
    cleaned: list[str] = []
    seen: set[str] = set()
    for t in tags:
        s = str(t).strip().lstrip("#")
        if not s or len(s) > 80:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(s[:80])
        if len(cleaned) >= 40:
            break
    pipe = dict(rev.script_pipeline_json or {})
    yt = dict(pipe.get("youtube") or {})
    yt["tags"] = cleaned
    if description is not None:
        yt["description"] = description.strip()[:4000]
    pipe["youtube"] = yt
    rev.script_pipeline_json = pipe
    db.commit()
    db.refresh(rev)
    return rev
