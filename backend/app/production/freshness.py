"""Phase 8A claim freshness — classify, revalidate, replace or remove.

Incorrect / stale claims are deleted (or rewritten in place). We do not keep
superseded rows in the ledger — only fresh, accurate claims belong there.
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import IngestionJob, ProductionClaim, ProductionProject, ProductionSource
from app.production.constants import (
    CLAIM_REJECTED,
    CLAIM_SUPERSEDED,
    CLAIM_SUPPORTED,
    CLAIM_VERIFIED,
    FRESH_CLASS_COMPANY,
    FRESH_CLASS_CURRENT_STAT,
    FRESH_CLASS_HISTORICAL,
    FRESH_CLASS_INFERENCE,
    FRESH_CLASS_OTHER,
    FRESH_CLASS_POLICY,
    FRESH_CLASS_RECORD,
    FRESH_STATUS_CURRENT,
    FRESH_STATUS_NA,
    FRESH_STATUS_STALE,
    FRESH_STATUS_SUPERSEDED,
    FRESH_STATUS_UNCHECKED,
    PROJECT_FRESHNESS_FAILED,
    PROJECT_FRESHNESS_PASSED,
    PROJECT_FRESHNESS_RUNNING,
    PROJECT_FRESHNESS_UNCHECKED,
    PROMPT_CLAIM_FRESHNESS,
    SCRIPT_USABLE_STATUSES,
    TIME_SENSITIVE_FRESHNESS_CLASSES,
)
from app.production.openai_client import OpenAIClient, parse_json_object
from app.auth.caps import assert_can_enqueue_job

log = get_logger("production.freshness")

_RECORD_RE = re.compile(
    r"\b(all[- ]?time\s+(?:high|record|peak)|highest (?:ever|on record)|"
    r"record (?:high|level|total)|never been higher|nearing an all[- ]?time)\b",
    re.I,
)
_CURRENT_RE = re.compile(
    r"\b(currently|as of|today|this year|this quarter|q[1-4]\s*20\d{2}|20\d{2}|"
    r"latest|now |trillion|billion|percent|%|average|balances? (?:are|stand|reached))\b",
    re.I,
)
_POLICY_RE = re.compile(
    r"\b(should (?:require|mandate)|imagine if|federal (?:law|rules?) (?:should|could|must)|"
    r"regulation|disclosure|congress|cfpb|policymaker)\b",
    re.I,
)
_COMPANY_RE = re.compile(
    r"\b(exploring|reportedly|announced|plans to|is considering|chase|j\.?p\.?\s*morgan)\b",
    re.I,
)
_HISTORICAL_RE = re.compile(
    r"\b(in the 19\d{2}s|became widespread|historically|originally|decades ago)\b",
    re.I,
)


def classify_freshness_class(claim_text: str, *, claim_type: str | None = None) -> str:
    text = claim_text or ""
    ctype = (claim_type or "").lower()
    if ctype in {"inference", "supported_inference"} or "designed to" in text.lower():
        if _RECORD_RE.search(text) or _CURRENT_RE.search(text):
            pass  # still may be time-sensitive fact mixed with inference
        else:
            return FRESH_CLASS_INFERENCE
    if _RECORD_RE.search(text):
        return FRESH_CLASS_RECORD
    if _POLICY_RE.search(text) and (
        "should" in text.lower() or "imagine" in text.lower() or "could help" in text.lower()
    ):
        return FRESH_CLASS_POLICY
    if _COMPANY_RE.search(text) and _CURRENT_RE.search(text):
        return FRESH_CLASS_COMPANY
    if _HISTORICAL_RE.search(text) and not _CURRENT_RE.search(text):
        return FRESH_CLASS_HISTORICAL
    if _CURRENT_RE.search(text):
        return FRESH_CLASS_CURRENT_STAT
    return FRESH_CLASS_OTHER


def apply_initial_freshness(claim: ProductionClaim) -> None:
    """Set class + status before first revalidation."""
    fclass = classify_freshness_class(claim.claim_text, claim_type=claim.claim_type)
    claim.freshness_class = fclass
    if not claim.claim_family_id:
        claim.claim_family_id = claim.id
    if fclass == FRESH_CLASS_HISTORICAL or fclass == FRESH_CLASS_INFERENCE:
        claim.freshness_status = FRESH_STATUS_NA
        claim.freshness_notes = "Not time-sensitive; live revalidation not required."
    elif fclass not in TIME_SENSITIVE_FRESHNESS_CLASSES:
        claim.freshness_status = FRESH_STATUS_NA
        claim.freshness_notes = "Classified non-time-sensitive."
    else:
        claim.freshness_status = FRESH_STATUS_UNCHECKED
        claim.freshness_notes = None


def claim_is_script_fresh(claim: ProductionClaim) -> bool:
    """Time-sensitive claims must be current (not unchecked/stale/superseded)."""
    if claim.status in {CLAIM_SUPERSEDED, CLAIM_REJECTED}:
        return False
    if claim.freshness_status == FRESH_STATUS_SUPERSEDED:
        return False
    if claim.freshness_class in TIME_SENSITIVE_FRESHNESS_CLASSES:
        return claim.freshness_status == FRESH_STATUS_CURRENT
    return claim.freshness_status in {FRESH_STATUS_NA, FRESH_STATUS_CURRENT}


def sync_script_usable_for_freshness(claim: ProductionClaim) -> None:
    """Verified/stale time-sensitive claims cannot stay script_usable."""
    if claim.status in {CLAIM_SUPERSEDED, CLAIM_REJECTED} or claim.freshness_status == FRESH_STATUS_SUPERSEDED:
        claim.script_usable = False
        return
    if claim.status not in SCRIPT_USABLE_STATUSES:
        claim.script_usable = False
        return
    if not (claim.evidence_json or []):
        claim.script_usable = False
        return
    if claim.freshness_class in TIME_SENSITIVE_FRESHNESS_CLASSES:
        if claim.freshness_status != FRESH_STATUS_CURRENT:
            claim.script_usable = False
            return
    # keep existing script_usable True if otherwise ok
    if claim.status in SCRIPT_USABLE_STATUSES and (claim.evidence_json or []):
        claim.script_usable = True


def _project_freshness_gate_ok(claims: list[ProductionClaim]) -> tuple[bool, list[str]]:
    """Only script-usable time-sensitive claims can block the gate.

    Unsupported / rejected / non-usable rows may stay unchecked without failing
    the project — they cannot enter the script anyway.
    """
    blockers: list[str] = []
    for c in claims:
        if c.status in {CLAIM_SUPERSEDED, CLAIM_REJECTED} or c.freshness_status == FRESH_STATUS_SUPERSEDED:
            continue
        if not c.script_usable:
            continue
        if c.freshness_class not in TIME_SENSITIVE_FRESHNESS_CLASSES:
            continue
        if c.freshness_status == FRESH_STATUS_UNCHECKED:
            blockers.append(f"{c.id[:8]} unchecked: {c.claim_text[:80]}")
        elif c.freshness_status == FRESH_STATUS_STALE:
            blockers.append(f"{c.id[:8]} stale: {c.claim_text[:80]}")
    return (len(blockers) == 0), blockers


def build_freshness_report(claims: list[ProductionClaim], *, updates: list[dict[str, Any]]) -> dict[str, Any]:
    active = [
        c
        for c in claims
        if c.status not in {CLAIM_SUPERSEDED, CLAIM_REJECTED}
        and c.freshness_status != FRESH_STATUS_SUPERSEDED
    ]
    ok, blockers = _project_freshness_gate_ok(active)
    by_status: dict[str, int] = {}
    by_class: dict[str, int] = {}
    for c in active:
        by_status[c.freshness_status] = by_status.get(c.freshness_status, 0) + 1
        by_class[c.freshness_class] = by_class.get(c.freshness_class, 0) + 1
    return {
        "version": "freshness_v1",
        "checked_at": now_utc().isoformat(),
        "gate_passed": ok,
        "blockers": blockers,
        "counts": {
            "active_claims": len(active),
            "by_freshness_status": by_status,
            "by_freshness_class": by_class,
            "script_usable": sum(1 for c in active if c.script_usable),
            "updates": len(updates),
        },
        "updates": updates,
    }


def revalidate_project_claims(
    db: Session,
    project: ProductionProject,
    *,
    settings: Settings | None = None,
    client: OpenAIClient | None = None,
) -> dict[str, Any]:
    """Classify + revalidate time-sensitive claims; supersede with replacements when needed."""
    settings = settings or get_settings()
    owns_client = client is None
    client = client or OpenAIClient(settings=settings)
    updates: list[dict[str, Any]] = []

    try:
        project.freshness_status = PROJECT_FRESHNESS_RUNNING
        db.commit()

        claims = (
            db.query(ProductionClaim)
            .filter(ProductionClaim.project_id == project.id)
            .order_by(ProductionClaim.sort_order.asc())
            .all()
        )
        sources = (
            db.query(ProductionSource)
            .filter(ProductionSource.project_id == project.id)
            .all()
        )
        source_by_id = {s.id: s for s in sources}

        for c in claims:
            if not c.freshness_class or c.freshness_class == "other":
                apply_initial_freshness(c)
            elif not c.claim_family_id:
                c.claim_family_id = c.id

        # Only revalidate active time-sensitive claims
        to_check = [
            c
            for c in claims
            if c.status != CLAIM_SUPERSEDED
            and c.freshness_status != FRESH_STATUS_SUPERSEDED
            and c.freshness_class in TIME_SENSITIVE_FRESHNESS_CLASSES
        ]

        if not to_check:
            for c in claims:
                sync_script_usable_for_freshness(c)
            report = build_freshness_report(claims, updates=[])
            project.freshness_report_json = report
            project.freshness_status = (
                PROJECT_FRESHNESS_PASSED if report["gate_passed"] else PROJECT_FRESHNESS_FAILED
            )
            db.commit()
            return report

        payload = []
        for c in to_check:
            ev = []
            for e in c.evidence_json or []:
                if not isinstance(e, dict):
                    continue
                sid = e.get("source_id")
                src = source_by_id.get(str(sid)) if sid else None
                ev.append(
                    {
                        "source_id": sid,
                        "excerpt": e.get("excerpt"),
                        "source_title": src.title if src else None,
                        "source_url": src.canonical_url if src else None,
                        "published_at": src.published_at.isoformat() if src and src.published_at else None,
                    }
                )
            payload.append(
                {
                    "claim_id": c.id,
                    "claim_text": c.claim_text,
                    "status": c.status,
                    "freshness_class": c.freshness_class,
                    "evidence": ev,
                }
            )

        system = (
            "You are a factuality / freshness auditor for a finance documentary Claim Ledger. "
            "Today's date context: September 2026. "
            "For EACH claim, decide if it is still accurate and current for its freshness_class. "
            "Return JSON: {\"results\":[{\"claim_id\":str, \"verdict\":\"current|stale|uncertain\", "
            "\"reason\":str, \"replacement_claim_text\":str|null, "
            "\"replacement_status\":\"verified|supported_inference|disputed|unsupported|outdated\", "
            "\"authoritative_hint\":str}]}. "
            "HARD RULES: "
            "1) RECORD claims must check whether a higher historical value exists. "
            "2) CURRENT_STATISTIC must use the latest known official figure (prefer NY Fed, Federal Reserve, CFPB). "
            "3) CURRENT_POLICY: if the script proposes a disclosure/law that already exists, mark stale and replace. "
            "4) If you are not highly confident in an exact number, set verdict=stale or uncertain and set "
            "replacement_claim_text to null — NEVER invent a Fed/CFPB statistic. "
            "5) When replacing, the replacement MUST change incorrect numbers or false record/policy framing. "
            "Do not rephrase the same wrong figure. "
            "6) Prefer 'balances increased by $X' over 'consumers added $X in new debt' when data are aggregate balances. "
            "7) Known NY Fed Household Debt and Credit context as of mid-2026: Q2 2026 credit-card balances were "
            "about $1.263T (+$21B q/q); Q4 2025 was about $1.28T (higher than Q2 2026). Do not call $1.26T an all-time high."
        )
        user = json.dumps(
            {
                "prompt_version": PROMPT_CLAIM_FRESHNESS,
                "project_title": project.title_snapshot,
                "claims": payload,
            },
            ensure_ascii=False,
        )
        text, usage = client.complete_json(
            system=system, user=user, model=settings.production_llm_model
        )
        data = parse_json_object(text)
        results = data.get("results") or []
        by_id = {str(r.get("claim_id")): r for r in results if isinstance(r, dict)}

        checked_at = now_utc()
        remove_ids: list[str] = []

        for c in to_check:
            r = by_id.get(c.id) or {}
            verdict = str(r.get("verdict") or "uncertain").strip().lower()
            reason = str(r.get("reason") or "")[:800]
            c.freshness_checked_at = checked_at
            c.freshness_json = {
                "verdict": verdict,
                "reason": reason,
                "authoritative_hint": r.get("authoritative_hint"),
                "usage": usage,
            }

            if verdict == "current":
                c.freshness_status = FRESH_STATUS_CURRENT
                c.freshness_notes = reason or "Revalidated as current."
                sync_script_usable_for_freshness(c)
                updates.append(
                    {
                        "claim_id": c.id,
                        "action": "confirmed_current",
                        "claim_text": c.claim_text[:200],
                        "reason": reason,
                    }
                )
                continue

            # stale / uncertain: rewrite in place if we have a substantive fix, else delete
            replacement = (r.get("replacement_claim_text") or "").strip()
            old_text = c.claim_text.strip()
            old_nums = set(re.findall(r"\d[\d,\.]*", old_text))
            new_nums = set(re.findall(r"\d[\d,\.]*", replacement)) if replacement else set()
            substantive = bool(replacement) and replacement != old_text and (
                old_nums != new_nums
                or len(replacement) < len(old_text) * 0.7
                or any(
                    k in reason.lower()
                    for k in ("incorrect", "outdated", "wrong", "already", "instead", "replace")
                )
            )
            if substantive and old_nums == new_nums and verdict != "stale":
                # Synonym-only rewrite — do not keep a lookalike; drop the bad claim
                substantive = False

            if substantive:
                old_snapshot = c.claim_text[:200]
                new_status = str(r.get("replacement_status") or CLAIM_VERIFIED).strip().lower()
                if new_status not in {
                    CLAIM_VERIFIED,
                    CLAIM_SUPPORTED,
                    "disputed",
                    "unsupported",
                }:
                    new_status = CLAIM_VERIFIED
                c.claim_text = replacement[:2000]
                c.status = new_status
                c.freshness_class = classify_freshness_class(
                    replacement, claim_type=c.claim_type
                )
                c.freshness_status = FRESH_STATUS_CURRENT
                c.freshness_notes = (reason or "Rewritten to current wording.")[:800]
                c.freshness_json = {
                    "verdict": verdict,
                    "reason": reason,
                    "replaced_text": old_snapshot,
                    "authoritative_hint": r.get("authoritative_hint"),
                    "usage": usage,
                }
                c.superseded_by_claim_id = None
                sync_script_usable_for_freshness(c)
                updates.append(
                    {
                        "claim_id": c.id,
                        "action": "rewritten",
                        "old_text": old_snapshot,
                        "new_text": replacement[:200],
                        "reason": reason,
                    }
                )
            else:
                # Incorrect / unverifiable — remove from ledger entirely (defer delete)
                updates.append(
                    {
                        "claim_id": c.id,
                        "action": "removed",
                        "claim_text": c.claim_text[:200],
                        "reason": reason
                        or "Freshness check rejected claim; removed (no usable replacement).",
                    }
                )
                remove_ids.append(c.id)

        if remove_ids:
            (
                db.query(ProductionClaim)
                .filter(ProductionClaim.id.in_(remove_ids))
                .delete(synchronize_session=False)
            )
            db.expire_all()

        db.flush()

        # Refresh NA classes script_usable
        all_claims = (
            db.query(ProductionClaim)
            .filter(ProductionClaim.project_id == project.id)
            .order_by(ProductionClaim.sort_order.asc())
            .all()
        )
        for c in all_claims:
            if c.freshness_class not in TIME_SENSITIVE_FRESHNESS_CLASSES:
                if c.freshness_status == FRESH_STATUS_UNCHECKED:
                    apply_initial_freshness(c)
            sync_script_usable_for_freshness(c)

        report = build_freshness_report(all_claims, updates=updates)
        project.freshness_report_json = report
        project.freshness_status = (
            PROJECT_FRESHNESS_PASSED if report["gate_passed"] else PROJECT_FRESHNESS_FAILED
        )
        meta = dict(project.metadata_json or {})
        meta["freshness"] = {
            "gate_passed": report["gate_passed"],
            "checked_at": report["checked_at"],
            "updates": len(updates),
        }
        project.metadata_json = meta
        db.commit()
        return report
    except Exception:
        project.freshness_status = PROJECT_FRESHNESS_FAILED
        db.commit()
        raise
    finally:
        if owns_client:
            client.close()


def enqueue_claim_revalidation(db: Session, workspace_id: str, project_id: str) -> IngestionJob:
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
    claim_count = (
        db.query(ProductionClaim)
        .filter(ProductionClaim.project_id == project_id)
        .count()
    )
    if claim_count < 1:
        raise ValueError("No claims to revalidate — run research first")

    assert_can_enqueue_job(db, workspace_id)
    existing = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.job_type == "revalidate_claims",
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return existing

    job = IngestionJob(
        id=new_id(),
        job_type="revalidate_claims",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref=project_id,
        provider="production",
        progress={"stage": "queued", "project_id": project_id, "label": "Queued claim revalidation…"},
    )
    project.freshness_status = PROJECT_FRESHNESS_RUNNING
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def run_revalidate_claims_job(db: Session, job: IngestionJob) -> None:
    project_id = job.input_ref
    if not project_id:
        job.status = "failed"
        job.error = "revalidate_claims missing project id"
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
    job.progress = {
        "stage": "revalidate",
        "project_id": project_id,
        "label": "Revalidating time-sensitive claims…",
    }
    db.commit()

    try:
        report = revalidate_project_claims(db, project)
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        job.item_count = int((report.get("counts") or {}).get("updates") or 0)
        job.progress = {
            "stage": "done",
            "project_id": project_id,
            "label": "Freshness check complete",
            "gate_passed": report.get("gate_passed"),
            "updates": (report.get("counts") or {}).get("updates"),
        }
        db.commit()
    except Exception as exc:
        log.exception("revalidate_claims_failed", project_id=project_id)
        project.freshness_status = PROJECT_FRESHNESS_FAILED
        job.status = "failed"
        job.error = str(exc)[:2000]
        job.finished_at = now_utc()
        job.progress = {"stage": "failed", "project_id": project_id, "label": "Freshness check failed"}
        db.commit()
