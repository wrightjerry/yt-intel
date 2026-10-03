"""Phase 8A research + creative pipeline."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.config import get_settings
from app.discovery.dataforseo import DataForSEOClient, dataforseo_configured
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import (
    IngestionJob,
    OpportunityCandidate,
    ProductionClaim,
    ProductionProject,
    ProductionSource,
)
from app.production.claims import normalize_claim
from app.production.constants import (
    EXCERPT_MAX_CHARS,
    MAX_EXTERNAL_NEWS,
    PROMPT_CLAIMS,
    PROMPT_COMPETITOR_GAP,
    PROMPT_CREATIVE_BRIEF,
    PROMPT_STORY_ARCHITECTURE,
    PROJECT_STATUS_APPROVED_SCRIPT,
    PROJECT_STATUS_DRAFT,
    PROJECT_STATUS_RESEARCHING,
    PROJECT_STATUS_RESEARCH_READY,
    RESEARCH_COMPLETED,
    RESEARCH_FAILED,
    RESEARCH_PENDING,
    RESEARCH_RUNNING,
)
from app.production.context import pack_opportunity_context
from app.production.openai_client import OpenAIClient, parse_json_object

log = get_logger("production.pipeline")

RESEARCH_STAGE_LABELS: dict[str, str] = {
    "queued": "Queued — waiting for worker…",
    "context": "Packing opportunity + channel context…",
    "sources": "Gathering internal + external sources…",
    "claims": "Extracting Claim Ledger…",
    "freshness": "Revalidating claim freshness…",
    "competitor": "Analyzing competitor / audience gaps…",
    "brief": "Writing creative brief…",
    "architecture": "Designing story architecture…",
    "creative": "Building brief + architecture…",
    "done": "Research complete",
    "failed": "Research failed",
}


def _set_research_progress(
    job: IngestionJob,
    progress: dict[str, Any],
    *,
    stage: str,
    **extra: Any,
) -> dict[str, Any]:
    progress["stage"] = stage
    progress["label"] = RESEARCH_STAGE_LABELS.get(stage, stage)
    for k, v in extra.items():
        if v is not None:
            progress[k] = v
    job.progress = dict(progress)
    return progress


def create_project(db: Session, workspace_id: str, opportunity_id: str) -> ProductionProject:
    opp = (
        db.query(OpportunityCandidate)
        .filter(
            OpportunityCandidate.id == opportunity_id,
            OpportunityCandidate.workspace_id == workspace_id,
        )
        .first()
    )
    if not opp:
        raise ValueError("Opportunity not found")
    project = ProductionProject(
        id=new_id(),
        workspace_id=workspace_id,
        opportunity_candidate_id=opp.id,
        title_snapshot=opp.title,
        status=PROJECT_STATUS_DRAFT,
        current_stage="8a",
        research_status=RESEARCH_PENDING,
        prompt_versions_json={},
        metadata_json={},
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def enqueue_research(db: Session, workspace_id: str, project_id: str) -> IngestionJob:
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
    assert_can_enqueue_job(db, workspace_id)
    existing = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.job_type == "research_project",
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return existing
    job = IngestionJob(
        id=new_id(),
        job_type="research_project",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref=project_id,
        provider="production",
        progress={
            "stage": "queued",
            "label": RESEARCH_STAGE_LABELS["queued"],
            "project_id": project_id,
        },
    )
    project.research_status = RESEARCH_PENDING
    project.status = PROJECT_STATUS_DRAFT
    project.error = None
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def approve_for_script(db: Session, workspace_id: str, project_id: str) -> ProductionProject:
    from app.production.constants import (
        PROJECT_FRESHNESS_PASSED,
        TIME_SENSITIVE_FRESHNESS_CLASSES,
        FRESH_STATUS_CURRENT,
        FRESH_STATUS_SUPERSEDED,
        CLAIM_SUPERSEDED,
        CLAIM_REJECTED,
    )

    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise ValueError("Project not found")
    if project.research_status != RESEARCH_COMPLETED:
        raise ValueError("Research must be completed before approval")

    claims = (
        db.query(ProductionClaim)
        .filter(ProductionClaim.project_id == project_id)
        .all()
    )
    blockers = []
    for c in claims:
        if c.status in {CLAIM_SUPERSEDED, CLAIM_REJECTED} or c.freshness_status == FRESH_STATUS_SUPERSEDED:
            continue
        if c.freshness_class in TIME_SENSITIVE_FRESHNESS_CLASSES:
            if c.freshness_status != FRESH_STATUS_CURRENT:
                blockers.append(c.claim_text[:100])
    if blockers:
        raise ValueError(
            "Freshness gate failed — revalidate claims first. "
            f"{len(blockers)} time-sensitive claim(s) are not current "
            f"(e.g. “{blockers[0]}…”)."
        )
    if getattr(project, "freshness_status", None) not in {PROJECT_FRESHNESS_PASSED, None}:
        # Allow pass if all time-sensitive are current even if status lagging
        if project.freshness_status not in {PROJECT_FRESHNESS_PASSED}:
            # double-check: if no blockers above, force passed
            project.freshness_status = PROJECT_FRESHNESS_PASSED

    project.status = PROJECT_STATUS_APPROVED_SCRIPT
    db.commit()
    db.refresh(project)
    return project


def disable_claim(db: Session, workspace_id: str, project_id: str, claim_id: str) -> ProductionClaim:
    claim = (
        db.query(ProductionClaim)
        .filter(
            ProductionClaim.id == claim_id,
            ProductionClaim.project_id == project_id,
            ProductionClaim.workspace_id == workspace_id,
        )
        .first()
    )
    if not claim:
        raise ValueError("Claim not found")
    claim.script_usable = False
    meta = dict(claim.freshness_json or {})
    meta["disabled"] = True
    meta["disabled_at"] = now_utc().isoformat()
    claim.freshness_json = meta
    if claim.freshness_notes:
        claim.freshness_notes = f"{claim.freshness_notes} | Disabled for script use."[:800]
    else:
        claim.freshness_notes = "Disabled for script use."
    db.commit()
    db.refresh(claim)
    return claim


def run_research_job(db: Session, job: IngestionJob) -> None:
    settings = get_settings()
    project_id = job.input_ref
    if not project_id:
        job.status = "failed"
        job.error = "research_project missing project id"
        job.finished_at = now_utc()
        db.commit()
        return

    project = (
        db.query(ProductionProject)
        .filter(
            ProductionProject.id == project_id,
            ProductionProject.workspace_id == job.workspace_id,
        )
        .first()
    )
    if not project:
        job.status = "failed"
        job.error = "Project not found"
        job.finished_at = now_utc()
        db.commit()
        return

    job.status = "running"
    job.started_at = job.started_at or now_utc()
    job.attempts = int(job.attempts or 0) + 1
    project.status = PROJECT_STATUS_RESEARCHING
    project.research_status = RESEARCH_RUNNING
    project.error = None
    progress: dict[str, Any] = {"project_id": project_id}
    _set_research_progress(job, progress, stage="context")
    db.commit()

    client = OpenAIClient(settings=settings)
    model = settings.production_llm_model
    try:
        ctx = pack_opportunity_context(db, job.workspace_id, project.opportunity_candidate_id)
        _set_research_progress(job, progress, stage="sources")
        db.commit()

        # Clear prior run artifacts for idempotent re-run
        db.query(ProductionClaim).filter(ProductionClaim.project_id == project.id).delete(
            synchronize_session=False
        )
        db.query(ProductionSource).filter(ProductionSource.project_id == project.id).delete(
            synchronize_session=False
        )
        db.expire_all()
        db.flush()

        seen_hashes: set[str] = set()
        sources = _build_internal_sources(db, project, ctx, seen_hashes)
        thin_external = False
        if dataforseo_configured(settings):
            try:
                sources.extend(_fetch_external_sources(db, project, ctx, seen_hashes))
            except Exception as exc:
                log.warning("external_research_failed", error=str(exc))
                thin_external = True
                progress["external_warning"] = str(exc)[:300]
        else:
            thin_external = True
            progress["external_warning"] = "DataForSEO unavailable — internal sources only"

        source_ids = {s.id for s in sources}
        _set_research_progress(
            job, progress, stage="claims", source_count=len(sources)
        )
        db.commit()

        claims_raw = _extract_claims(client, model=model, ctx=ctx, sources=sources)
        claim_rows = []
        for i, raw in enumerate(claims_raw):
            norm = normalize_claim(raw, known_source_ids=source_ids)
            if not norm:
                continue
            row = ProductionClaim(
                id=new_id(),
                workspace_id=project.workspace_id,
                project_id=project.id,
                sort_order=i,
                **norm,
            )
            row.claim_family_id = row.id
            from app.production.freshness import apply_initial_freshness

            apply_initial_freshness(row)
            db.add(row)
            claim_rows.append(row)
        db.flush()

        _set_research_progress(
            job, progress, stage="freshness", claim_count=len(claim_rows)
        )
        db.commit()

        from app.production.freshness import revalidate_project_claims

        freshness_report = revalidate_project_claims(db, project, client=client)
        # refresh claim_rows after possible supersedes/removals
        claim_rows = (
            db.query(ProductionClaim)
            .filter(ProductionClaim.project_id == project.id)
            .order_by(ProductionClaim.sort_order.asc())
            .all()
        )

        _set_research_progress(job, progress, stage="competitor")
        db.commit()
        competitor = _competitor_gap(client, model=model, ctx=ctx)

        _set_research_progress(job, progress, stage="brief")
        db.commit()
        brief = _creative_brief(client, model=model, ctx=ctx, claims=claim_rows, competitor=competitor)

        _set_research_progress(job, progress, stage="architecture")
        db.commit()
        story = _story_architecture(client, model=model, ctx=ctx, brief=brief)

        project.competitor_analysis_json = competitor
        project.creative_brief_json = brief
        project.story_architecture_json = story
        project.research_gaps_json = {
            "thin_external_research": thin_external,
            "gaps": competitor.get("research_gaps") or competitor.get("gaps") or [],
        }
        project.original_angle_text = (
            (brief.get("original_angle") or competitor.get("original_angle") or project.title_snapshot)
            if isinstance(brief, dict)
            else project.title_snapshot
        )
        project.prompt_versions_json = {
            "claims": PROMPT_CLAIMS,
            "competitor_gap": PROMPT_COMPETITOR_GAP,
            "creative_brief": PROMPT_CREATIVE_BRIEF,
            "story_architecture": PROMPT_STORY_ARCHITECTURE,
            "model": model,
        }
        project.metadata_json = {
            **(project.metadata_json or {}),
            "source_count": len(sources),
            "claim_count": len(claim_rows),
            "script_usable_claims": sum(1 for c in claim_rows if c.script_usable),
            "thin_external_research": thin_external,
            "freshness_gate_passed": bool((freshness_report or {}).get("gate_passed")),
        }
        project.research_status = RESEARCH_COMPLETED
        project.status = PROJECT_STATUS_RESEARCH_READY
        project.error = None
        _set_research_progress(
            job,
            progress,
            stage="done",
            source_count=len(sources),
            claim_count=len(claim_rows),
        )
        job.item_count = len(claim_rows)
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        db.commit()
    except Exception as exc:
        log.exception("research_project_failed", project_id=project_id)
        project.research_status = RESEARCH_FAILED
        project.status = PROJECT_STATUS_DRAFT
        project.error = str(exc)[:2000]
        job.status = "failed"
        job.error = str(exc)[:2000]
        job.finished_at = now_utc()
        _set_research_progress(job, progress, stage="failed")
        db.commit()
    finally:
        client.close()


def _content_hash(*parts: str | None) -> str:
    raw = "|".join((p or "").strip().lower() for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _add_source(
    db: Session,
    project: ProductionProject,
    *,
    seen_hashes: set[str],
    content_hash: str,
    **kwargs: Any,
) -> ProductionSource | None:
    if content_hash in seen_hashes:
        return None
    seen_hashes.add(content_hash)
    row = ProductionSource(
        id=new_id(),
        workspace_id=project.workspace_id,
        project_id=project.id,
        content_hash=content_hash,
        retrieved_at=datetime.now(timezone.utc),
        **kwargs,
    )
    db.add(row)
    return row


def _build_internal_sources(
    db: Session,
    project: ProductionProject,
    ctx: dict[str, Any],
    seen_hashes: set[str],
) -> list[ProductionSource]:
    out: list[ProductionSource] = []
    opp = ctx["opportunity"]
    excerpt = json.dumps(
        {
            "title": opp.get("title"),
            "angle": opp.get("angle_text"),
            "gap_kinds": opp.get("gap_kinds"),
            "differentiation_notes": opp.get("differentiation_notes"),
            "negatives": opp.get("negatives"),
            "evidence": ctx.get("evidence"),
        },
        ensure_ascii=False,
    )[:EXCERPT_MAX_CHARS]
    row = _add_source(
        db,
        project,
        seen_hashes=seen_hashes,
        content_hash=_content_hash("opportunity", project.opportunity_candidate_id, excerpt[:200]),
        canonical_url=None,
        title=f"Opportunity: {opp.get('title')}",
        publisher="yt-intel",
        source_type="internal",
        source_quality="primary",
        excerpt=excerpt,
        notes="Phase 7 opportunity + evidence pack",
        raw_metadata_json={"kind": "opportunity_context"},
    )
    if row:
        out.append(row)

    for d in ctx.get("discovery") or []:
        for ev in d.get("evidence") or []:
            url = ev.get("url")
            title = ev.get("title") or d.get("title") or "Discovery evidence"
            h = _content_hash(url, title)
            src = _add_source(
                db,
                project,
                seen_hashes=seen_hashes,
                content_hash=h,
                canonical_url=url,
                title=str(title)[:500],
                publisher=ev.get("publisher"),
                source_type="internal",
                source_quality="high_quality_secondary",
                excerpt=(d.get("summary") or "")[:EXCERPT_MAX_CHARS] or None,
                notes="Linked discovery evidence",
                raw_metadata_json={"kind": "discovery", "discovery_id": d.get("id")},
            )
            if src:
                out.append(src)

    titles = ctx.get("recent_competitor_titles") or []
    if titles:
        excerpt = "Recent competitor titles:\n" + "\n".join(f"- {t}" for t in titles[:25])
        src = _add_source(
            db,
            project,
            seen_hashes=seen_hashes,
            content_hash=_content_hash("titles", excerpt[:200]),
            title="Competitor title landscape (workspace)",
            publisher="yt-intel",
            source_type="internal",
            source_quality="secondary",
            excerpt=excerpt[:EXCERPT_MAX_CHARS],
            notes="Phase 1 video titles in workspace",
            raw_metadata_json={"kind": "competitor_titles"},
        )
        if src:
            out.append(src)

    db.flush()
    return out


def _fetch_external_sources(
    db: Session,
    project: ProductionProject,
    ctx: dict[str, Any],
    seen_hashes: set[str],
) -> list[ProductionSource]:
    query = (ctx["opportunity"].get("title") or project.title_snapshot or "").strip()
    if not query:
        return []
    out: list[ProductionSource] = []
    with DataForSEOClient() as dfs:
        items = dfs.google_news(query, depth=MAX_EXTERNAL_NEWS)
        for item in items[:MAX_EXTERNAL_NEWS]:
            title = item.get("title") or "Untitled"
            url = item.get("url")
            excerpt = (item.get("snippet") or "")[:EXCERPT_MAX_CHARS] or None
            h = _content_hash(url, title)
            src = _add_source(
                db,
                project,
                seen_hashes=seen_hashes,
                content_hash=h,
                canonical_url=url,
                title=str(title)[:500],
                publisher=item.get("source") or item.get("domain"),
                source_type="journalism",
                source_quality="high_quality_secondary",
                excerpt=excerpt,
                notes=f"DataForSEO news for query: {query[:120]}",
                raw_metadata_json={"provider": "dataforseo", "raw": item},
            )
            if src:
                out.append(src)
    db.flush()
    return out


def _extract_claims(
    client: OpenAIClient,
    *,
    model: str,
    ctx: dict[str, Any],
    sources: list[ProductionSource],
) -> list[dict[str, Any]]:
    source_payload = [
        {
            "source_id": s.id,
            "title": s.title,
            "url": s.canonical_url,
            "excerpt": s.excerpt,
            "source_type": s.source_type,
        }
        for s in sources
    ]
    system = (
        "You extract factual claims ONLY from provided sources for a YouTube finance/business documentary. "
        "Return JSON object {\"claims\":[...]}. Each claim: claim_text, claim_type "
        "(fact|statistic|policy|inference|other), status "
        "(verified|supported_inference|disputed|unsupported|outdated), confidence 0-100, "
        "script_usable bool, evidence [{source_id, excerpt}], contradicting_sources []. "
        "Never invent facts not grounded in sources. If unsure, status=unsupported and script_usable=false. "
        "For current stats/records/policy, prefer precise wording from the source; do not upgrade "
        "'near record' into 'all-time high' unless the source says so."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_CLAIMS,
            "opportunity": ctx["opportunity"],
            "sources": source_payload,
        },
        ensure_ascii=False,
    )
    text, _usage = client.complete_json(system=system, user=user, model=model)
    data = parse_json_object(text)
    claims = data.get("claims") or []
    return [c for c in claims if isinstance(c, dict)]


def _competitor_gap(client: OpenAIClient, *, model: str, ctx: dict[str, Any]) -> dict[str, Any]:
    system = (
        "Analyze competitor coverage gaps for a documentary opportunity. "
        "Use ONLY the provided workspace intelligence (titles, opportunity notes, evidence). "
        "Return JSON with keys: already_explained, repeatedly_emphasized, audience_asks, "
        "audience_missing, competitors_ignore, research_gaps, original_angle. Arrays of short strings."
    )
    user = json.dumps({"prompt_version": PROMPT_COMPETITOR_GAP, "context": ctx}, ensure_ascii=False)
    text, _ = client.complete_json(system=system, user=user, model=model)
    return parse_json_object(text)


def _creative_brief(
    client: OpenAIClient,
    *,
    model: str,
    ctx: dict[str, Any],
    claims: list[ProductionClaim],
    competitor: dict[str, Any],
) -> dict[str, Any]:
    usable = [c.claim_text for c in claims if c.script_usable][:20]
    system = (
        "Create a creative brief for a business/economics YouTube documentary. "
        "Return JSON with: central_question, viewer_promise, core_thesis, initial_viewer_assumption, "
        "central_contradiction, financial_stakes, human_stakes, key_reveals (array), "
        "economic_mechanism, story_framework, emotional_arc, ending_payoff, original_angle."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_CREATIVE_BRIEF,
            "opportunity": ctx["opportunity"],
            "script_usable_claims": usable,
            "competitor_analysis": competitor,
        },
        ensure_ascii=False,
    )
    text, _ = client.complete_json(system=system, user=user, model=model)
    return parse_json_object(text)


def _story_architecture(
    client: OpenAIClient,
    *,
    model: str,
    ctx: dict[str, Any],
    brief: dict[str, Any],
) -> dict[str, Any]:
    system = (
        "Design story architecture (chapters/beats) for an ~11-16 minute documentary sketch "
        "(Phase 8B will expand spoken runtime within 11-20 minutes based on claim depth). "
        "Do NOT write full narration. Return JSON: {\"chapters\":[{\"id\",\"title\",\"purpose\","
        "\"beats\":[string],\"approx_minutes\"}], \"runtime_target_minutes\": number}."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_STORY_ARCHITECTURE,
            "opportunity_title": ctx["opportunity"].get("title"),
            "brief": brief,
        },
        ensure_ascii=False,
    )
    text, _ = client.complete_json(system=system, user=user, model=model)
    return parse_json_object(text)
