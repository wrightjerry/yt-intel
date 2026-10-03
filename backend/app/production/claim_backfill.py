"""Targeted Phase 8A claim backfill — topic-agnostic research requests.

When 8B needs a fact that is missing from the Claim Ledger, the user submits
research questions here. We search authoritative/news sources, extract claims
ONLY from those sources, and append them to the ledger. We never invent figures.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.config import Settings, get_settings
from app.discovery.dataforseo import DataForSEOClient, dataforseo_configured
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import IngestionJob, ProductionClaim, ProductionProject, ProductionSource
from app.production.claims import normalize_claim
from app.production.constants import (
    CLAIM_BACKFILL_NOTES_MAX_CHARS,
    CLAIM_REJECTED,
    CLAIM_SUPPORTED,
    CLAIM_UNSUPPORTED,
    CLAIM_VERIFIED,
    EXCERPT_MAX_CHARS,
    FRESH_STATUS_CURRENT,
    MAX_EXTERNAL_NEWS,
    PROMPT_CLAIM_BACKFILL,
    PROJECT_FRESHNESS_PASSED,
    TIME_SENSITIVE_FRESHNESS_CLASSES,
)
from app.production.freshness import apply_initial_freshness, build_freshness_report, sync_script_usable_for_freshness
from app.production.openai_client import OpenAIClient, parse_json_object

log = get_logger("production.claim_backfill")

_URL_RE = re.compile(r"https?://[^\s\]\)\"'<>]+", re.I)

BACKFILL_STAGE_LABELS: dict[str, str] = {
    "queued": "Queued targeted claim research…",
    "parse": "Parsing research questions…",
    "sources": "Gathering sources for questions…",
    "extract": "Extracting claims from sources only…",
    "persist": "Writing Claim Ledger updates…",
    "done": "Claim backfill complete",
    "failed": "Claim backfill failed",
}


def reject_claim(
    db: Session,
    workspace_id: str,
    project_id: str,
    claim_id: str,
    *,
    reason: str | None = None,
) -> ProductionClaim:
    """Mark a claim rejected — stays in ledger for provenance, never script-usable."""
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
    note = (reason or "Rejected by editor — insufficient or incorrect support.").strip()[:800]
    claim.status = CLAIM_REJECTED
    claim.script_usable = False
    claim.freshness_notes = note
    meta = dict(claim.freshness_json or {})
    meta["rejected"] = True
    meta["reject_reason"] = note
    meta["rejected_at"] = now_utc().isoformat()
    claim.freshness_json = meta
    db.commit()
    db.refresh(claim)
    return claim


def enqueue_claim_backfill(
    db: Session,
    workspace_id: str,
    project_id: str,
    *,
    research_notes: str,
) -> IngestionJob:
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise RuntimeError("OPENAI_API_KEY is not set")

    notes = (research_notes or "").strip()
    if len(notes) < 12:
        raise ValueError("Research notes are required (ask specific factual questions)")
    if len(notes) > CLAIM_BACKFILL_NOTES_MAX_CHARS:
        raise ValueError(f"Research notes max {CLAIM_BACKFILL_NOTES_MAX_CHARS} characters")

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
            IngestionJob.job_type == "claim_backfill",
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return existing

    meta = dict(project.metadata_json or {})
    meta["claim_backfill_status"] = "running"
    project.metadata_json = meta

    job = IngestionJob(
        id=new_id(),
        job_type="claim_backfill",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref=project_id,
        provider="production",
        progress={
            "stage": "queued",
            "label": BACKFILL_STAGE_LABELS["queued"],
            "project_id": project_id,
            "research_notes": notes,
        },
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _hash(*parts: str | None) -> str:
    raw = "|".join((p or "").strip().lower() for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _add_source(
    db: Session,
    project: ProductionProject,
    *,
    seen: set[str],
    content_hash: str,
    **kwargs: Any,
) -> ProductionSource | None:
    if content_hash in seen:
        return None
    seen.add(content_hash)
    existing = (
        db.query(ProductionSource)
        .filter(
            ProductionSource.project_id == project.id,
            ProductionSource.content_hash == content_hash,
        )
        .first()
    )
    if existing:
        return existing
    row = ProductionSource(
        id=new_id(),
        workspace_id=project.workspace_id,
        project_id=project.id,
        content_hash=content_hash,
        retrieved_at=now_utc(),
        **kwargs,
    )
    db.add(row)
    return row


def run_claim_backfill_job(db: Session, job: IngestionJob) -> None:
    settings = get_settings()
    project_id = job.input_ref
    progress: dict[str, Any] = dict(job.progress or {})
    notes = str(progress.get("research_notes") or "").strip()[:CLAIM_BACKFILL_NOTES_MAX_CHARS]

    def commit(stage: str, **extra: Any) -> None:
        progress["stage"] = stage
        progress["label"] = BACKFILL_STAGE_LABELS.get(stage, stage)
        progress.update(extra)
        job.progress = dict(progress)
        db.commit()

    if not project_id or len(notes) < 12:
        job.status = "failed"
        job.error = "claim_backfill missing project or notes"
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
    commit("parse")

    client = OpenAIClient(settings=settings)
    try:
        questions = _parse_questions(client, settings, notes, project.title_snapshot)
        commit("sources", question_count=len(questions))
        existing_sources = (
            db.query(ProductionSource)
            .filter(ProductionSource.project_id == project.id)
            .order_by(ProductionSource.created_at.asc())
            .all()
        )
        seen = {s.content_hash for s in existing_sources if s.content_hash}
        new_sources, search_meta = _gather_question_sources(
            db,
            project,
            settings,
            questions,
            research_notes=notes,
            seen_hashes=seen,
        )
        all_sources = existing_sources + new_sources
        source_payload = [
            {
                "source_id": s.id,
                "title": s.title,
                "url": s.canonical_url,
                "publisher": s.publisher,
                "excerpt": s.excerpt,
                "source_type": s.source_type,
                "source_quality": s.source_quality,
            }
            for s in all_sources
        ]

        commit(
            "extract",
            source_count=len(all_sources),
            new_sources=len(new_sources),
            **search_meta,
        )
        extracted = _extract_claims_for_questions(
            client,
            settings,
            project_title=project.title_snapshot,
            questions=questions,
            sources=source_payload,
            research_notes=notes,
        )

        commit("persist")
        known_ids = {s.id for s in all_sources}
        max_sort = (
            db.query(ProductionClaim)
            .filter(ProductionClaim.project_id == project.id)
            .count()
        )
        created: list[dict[str, Any]] = []
        unresolved = list(extracted.get("unresolved") or [])

        for raw in extracted.get("claims") or []:
            if not isinstance(raw, dict):
                continue
            norm = normalize_claim(raw, known_source_ids=known_ids)
            if not norm:
                continue
            # Force non-usable if model marked attribution-only without evidence
            if not (norm.get("evidence_json") or []):
                norm["script_usable"] = False
                norm["status"] = "unsupported"
            # Key figures in claim_text must appear in evidence excerpts (anti-hallucination)
            if not _evidence_supports_key_figures(
                norm.get("claim_text") or "",
                norm.get("evidence_json") or [],
            ):
                unresolved.append(
                    f"{raw.get('research_question') or norm['claim_text'][:120]} "
                    "(extracted claim lacked key figures in source excerpts — not ledgered as usable)"
                )
                norm["script_usable"] = False
                if norm.get("status") in {CLAIM_VERIFIED, CLAIM_SUPPORTED, "verified", "supported_inference"}:
                    norm["status"] = CLAIM_UNSUPPORTED
            row = ProductionClaim(
                id=new_id(),
                workspace_id=project.workspace_id,
                project_id=project.id,
                sort_order=max_sort,
                **norm,
            )
            max_sort += 1
            row.claim_family_id = row.id
            apply_initial_freshness(row)
            # Historical research findings → N/A freshness when not time-sensitive
            fmeta = dict(row.freshness_json or {})
            fmeta["backfill"] = True
            fmeta["research_question"] = raw.get("research_question")
            fmeta["attribution_required"] = bool(raw.get("attribution_required"))
            fmeta["preferred_wording"] = raw.get("preferred_wording")
            fmeta["scope_notes"] = raw.get("scope_notes")
            row.freshness_json = fmeta
            if raw.get("attribution_required") and row.freshness_notes:
                row.freshness_notes = (
                    f"{row.freshness_notes} Attribution required: use researcher wording."
                )[:800]
            elif raw.get("attribution_required"):
                row.freshness_notes = (
                    "Attribution required: phrase as researchers' finding, not institutional decree."
                )
            sync_script_usable_for_freshness(row)
            # Research findings that are current_stat wrongly classified stay gated
            if row.freshness_class in TIME_SENSITIVE_FRESHNESS_CLASSES:
                if row.freshness_status == "unchecked":
                    # Prefer marking current for backfill only when evidence present + verified
                    if row.status in {CLAIM_VERIFIED, CLAIM_SUPPORTED} and (
                        row.evidence_json or []
                    ):
                        row.freshness_status = FRESH_STATUS_CURRENT
                        sync_script_usable_for_freshness(row)
            db.add(row)
            created.append(
                {
                    "claim_id": row.id,
                    "claim_text": row.claim_text[:240],
                    "status": row.status,
                    "script_usable": row.script_usable,
                    "research_question": raw.get("research_question"),
                }
            )

        db.flush()
        all_claims = (
            db.query(ProductionClaim)
            .filter(ProductionClaim.project_id == project.id)
            .order_by(ProductionClaim.sort_order.asc())
            .all()
        )
        report = build_freshness_report(
            all_claims,
            updates=[
                {
                    "action": "claim_backfill",
                    "created": len(created),
                    "unresolved": unresolved,
                    "questions": questions,
                }
            ],
        )
        # Don't fail project freshness solely because of unrelated stale rows mid-edit
        if report.get("gate_passed"):
            project.freshness_status = PROJECT_FRESHNESS_PASSED
        project.freshness_report_json = {
            **(project.freshness_report_json or {}),
            "backfill": {
                "created": created,
                "unresolved": unresolved,
                "questions": questions,
                "new_sources": len(new_sources),
            },
            "gate_passed": report.get("gate_passed"),
            "blockers": report.get("blockers") or [],
        }
        meta = dict(project.metadata_json or {})
        meta["script_usable_claims"] = sum(1 for c in all_claims if c.script_usable)
        meta["claim_backfill_status"] = "completed"
        meta["claim_backfill"] = {
            "created": len(created),
            "unresolved": len(unresolved),
        }
        project.metadata_json = meta

        commit(
            "done",
            created=len(created),
            unresolved_count=len(unresolved),
            unresolved=unresolved[:8],
        )
        job.item_count = len(created)
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        db.commit()
    except Exception as exc:
        log.exception("claim_backfill_failed", project_id=project_id)
        meta = dict(project.metadata_json or {})
        meta["claim_backfill_status"] = "failed"
        project.metadata_json = meta
        job.status = "failed"
        job.error = str(exc)[:2000]
        job.finished_at = now_utc()
        commit("failed")
        db.commit()
    finally:
        client.close()


def _parse_questions(
    client: OpenAIClient, settings: Settings, notes: str, project_title: str
) -> list[str]:
    # Prefer explicit line-split when user already numbered questions
    lines = [ln.strip(" -•\t") for ln in notes.splitlines() if ln.strip()]
    numbered = [ln for ln in lines if len(ln) > 20]
    if 1 <= len(numbered) <= 8 and len(notes) < 2500:
        # Use lines as questions when they look like discrete asks
        if any(ln[:2].isdigit() or ln.lower().startswith(("a.", "b.", "q")) for ln in numbered):
            return [ln[:400] for ln in numbered[:6]]

    system = (
        "You split editor research notes into discrete factual research questions "
        "for a documentary Claim Ledger. Topic varies by project. "
        "Return JSON {\"questions\":[string,...]} with 1-6 specific questions. "
        "Do not invent answers. Prefer primary-source searchable wording."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_CLAIM_BACKFILL,
            "project_title": project_title,
            "research_notes": notes,
        },
        ensure_ascii=False,
    )
    text, _ = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    qs = [str(q).strip()[:400] for q in (data.get("questions") or []) if str(q).strip()]
    if not qs:
        qs = [notes[:400]]
    return qs[:6]


def _gather_question_sources(
    db: Session,
    project: ProductionProject,
    settings: Settings,
    questions: list[str],
    *,
    research_notes: str,
    seen_hashes: set[str],
) -> tuple[list[ProductionSource], dict[str, Any]]:
    out: list[ProductionSource] = []
    meta: dict[str, Any] = {"search_queries": [], "search_errors": []}

    # URLs pasted in notes become explicit sources (topic-agnostic editor seeding)
    for url in _URL_RE.findall(research_notes or "")[:8]:
        url = url.rstrip(".,);]")
        h = _hash(url)
        src = _add_source(
            db,
            project,
            seen=seen_hashes,
            content_hash=h,
            canonical_url=url,
            title=url[:500],
            publisher=None,
            source_type="other",
            source_quality="unknown",
            excerpt=None,
            notes="Editor-supplied URL for claim backfill",
            raw_metadata_json={"kind": "claim_backfill", "provider": "editor_url"},
        )
        if src and src not in out:
            out.append(src)

    if not dataforseo_configured(settings):
        meta["search_errors"].append("DataForSEO not configured — only editor URLs + existing sources")
        db.flush()
        return out, meta

    # Build short search queries (SERP keywords, not full paragraphs)
    queries: list[str] = []
    for q in questions[:4]:
        short = _search_query_from_question(q)
        queries.append(short)
        # Also try a primary-source biased variant
        if "federal reserve" not in short.lower() and "fed " not in short.lower():
            queries.append(f"{short} Federal Reserve OR CFPB OR academic")
    queries = list(dict.fromkeys(queries))[:8]
    meta["search_queries"] = queries

    try:
        with DataForSEOClient() as dfs:
            for query in queries:
                batches: list[tuple[str, list[dict[str, Any]]]] = []
                try:
                    batches.append(("organic", dfs.google_organic(query, depth=min(8, MAX_EXTERNAL_NEWS + 2))))
                except Exception as exc:
                    meta["search_errors"].append(f"organic:{query[:60]}:{exc}")
                    log.warning("claim_backfill_organic_failed", query=query[:80], error=str(exc))
                try:
                    batches.append(("news", dfs.google_news(query, depth=min(5, MAX_EXTERNAL_NEWS))))
                except Exception as exc:
                    meta["search_errors"].append(f"news:{query[:60]}:{exc}")
                    log.warning("claim_backfill_news_failed", query=query[:80], error=str(exc))
                for kind, items in batches:
                    for item in items[:5]:
                        title = item.get("title") or "Untitled"
                        url = item.get("url")
                        if not url:
                            continue
                        excerpt = (item.get("snippet") or "")[:EXCERPT_MAX_CHARS] or None
                        h = _hash(url, title)
                        quality = "high_quality_secondary"
                        stype = "journalism" if kind == "news" else "other"
                        domain = (item.get("domain") or item.get("source") or "").lower()
                        if any(
                            d in domain
                            for d in (
                                "federalreserve.gov",
                                "newyorkfed.org",
                                "consumerfinance.gov",
                                "sec.gov",
                                "treasury.gov",
                                "bls.gov",
                                "census.gov",
                                "nih.gov",
                                "nasa.gov",
                            )
                        ):
                            quality = "primary"
                            stype = "government"
                        src = _add_source(
                            db,
                            project,
                            seen=seen_hashes,
                            content_hash=h,
                            canonical_url=url,
                            title=str(title)[:500],
                            publisher=item.get("source") or item.get("domain"),
                            source_type=stype,
                            source_quality=quality,
                            excerpt=excerpt,
                            notes=f"Claim backfill {kind} search: {query[:160]}",
                            raw_metadata_json={
                                "kind": "claim_backfill",
                                "question_query": query[:400],
                                "provider": "dataforseo",
                                "serp": kind,
                            },
                        )
                        if src and src not in out:
                            out.append(src)
        db.flush()
    except Exception as exc:
        meta["search_errors"].append(str(exc)[:300])
        log.warning("claim_backfill_source_search_failed", error=str(exc))
    return out, meta


def _search_query_from_question(question: str) -> str:
    """Compress a research question into a SERP keyword string."""
    q = re.sub(r"^[0-9a-zA-Z]+[\.\)]\s*", "", question.strip())
    q = re.sub(r"\s+", " ", q)
    # Drop instructional fluff
    for fluff in (
        "Prefer primary papers;",
        "require attribution wording like 'researchers estimated'.",
        "Extract only if present in sources; do not invent.",
        "What is the primary-source basis for",
        "What do Federal Reserve or academic researchers estimate as",
    ):
        q = q.replace(fluff, " ")
    q = re.sub(r"\s+", " ", q).strip()
    # Keep first ~12 words
    words = q.split()
    return " ".join(words[:12])[:120] or question[:120]


def _evidence_supports_key_figures(claim_text: str, evidence: list[dict[str, Any]]) -> bool:
    """Reject script-usable claims when numeric figures aren't in evidence excerpts."""
    blob = " ".join((ev.get("excerpt") or "") for ev in evidence).lower()
    blob_compact = re.sub(r"\s+", "", blob)
    if not blob_compact:
        # No excerpt at all — allow only if claim has no strong numeric claims
        return not bool(re.search(r"\d", claim_text))
    nums = re.findall(
        r"\$?\d+(?:\.\d+)?\s*(?:billion|million|trillion|percent|%)?",
        claim_text.lower(),
    )
    if not nums:
        return True
    for n in nums:
        lead = re.match(r"\$?(\d+(?:\.\d+)?)", n.strip())
        if not lead:
            continue
        number = lead.group(1)
        if number in blob_compact or number in blob:
            continue
        return False
    return True


def _extract_claims_for_questions(
    client: OpenAIClient,
    settings: Settings,
    *,
    project_title: str,
    questions: list[str],
    sources: list[dict[str, Any]],
    research_notes: str,
) -> dict[str, Any]:
    system = (
        "You extract factual claims for a YouTube documentary Claim Ledger from PROVIDED sources only. "
        "Topic varies by project — do not assume any industry.\n"
        "HARD RULES:\n"
        "- Never invent numbers, percentages, dollar amounts, or attributions not present in sources.\n"
        "- If a research question cannot be answered from sources, list it under unresolved.\n"
        "- Prefer primary/government/regulator/academic wording when present in sources.\n"
        "- For research papers/analyses: set attribution_required=true and preferred_wording "
        "like 'Researchers estimated…' — do not phrase as institutional decree unless the source does.\n"
        "- Historical research findings are allowed; mark claim_type accordingly "
        "(fact|statistic|research_finding|inference|other).\n"
        "- status verified only with clear source support; otherwise supported_inference or unsupported.\n"
        "- script_usable true only for verified/supported_inference with evidence.\n"
        "Return JSON: {\n"
        '  "claims":[{claim_text, claim_type, status, confidence, script_usable, '
        "evidence:[{source_id, excerpt}], contradicting_sources:[], research_question, "
        "attribution_required, preferred_wording, scope_notes}],\n"
        '  "unresolved":[string]\n'
        "}"
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_CLAIM_BACKFILL,
            "project_title": project_title,
            "research_notes": research_notes[:4000],
            "questions": questions,
            "sources": sources[:40],
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    data["_usage"] = usage
    if not isinstance(data.get("claims"), list):
        data["claims"] = []
    if not isinstance(data.get("unresolved"), list):
        data["unresolved"] = questions[:]
    return data
