"""Phase 8B script package — generate, normalize, approve, patch."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.config import get_settings
from app.ingestion.persist import new_id, now_utc
from app.models import (
    IngestionJob,
    ProductionClaim,
    ProductionProject,
    ProductionScriptRevision,
)
from app.production.constants import (
    BEAT_NARRATION_MAX_CHARS,
    BEAT_ROLES,
    BEAT_SECONDS_MAX,
    BEAT_SECONDS_MIN,
    EDITORIAL_NOTES_MAX_CHARS,
    PROJECT_STATUS_APPROVED_SCRIPT,
    PROJECT_STATUS_SCRIPT_APPROVED,
    PROJECT_STATUS_SCRIPT_READY,
    PROJECT_STATUS_SCRIPTING,
    PROJECT_STATUS_VOICE_APPROVED,
    PROJECT_STATUS_VOICE_READY,
    PROJECT_STATUS_VOICING,
    REVISION_APPROVED,
    REVISION_SUPERSEDED,
    SCRIPT_STATUS_APPROVED,
    SCRIPT_STATUS_FAILED,
    SCRIPT_STATUS_GENERATING,
    SCRIPT_STATUS_READY,
)

_SCRIPT_ELIGIBLE = frozenset(
    {
        PROJECT_STATUS_APPROVED_SCRIPT,
        PROJECT_STATUS_SCRIPTING,
        PROJECT_STATUS_SCRIPT_READY,
        PROJECT_STATUS_SCRIPT_APPROVED,
        # Allow re-script after later stages (regression / long-form upgrade)
        PROJECT_STATUS_VOICING,
        PROJECT_STATUS_VOICE_READY,
        PROJECT_STATUS_VOICE_APPROVED,
        # Legacy Phase 8D statuses (feature removed; keep unlock for old rows)
        "assembling",
        "assemble_ready",
        "assemble_approved",
    }
)


def ensure_unique_beat_ids(beats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate beat ids so React keys / downstream refs stay stable."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for i, b in enumerate(beats):
        bid = str(b.get("id") or f"b{i + 1}").strip() or f"b{i + 1}"
        if bid in seen:
            base = bid
            n = 2
            while f"{base}_{n}" in seen:
                n += 1
            bid = f"{base}_{n}"
        seen.add(bid)
        nb = dict(b)
        nb["id"] = bid
        out.append(nb)
    return out


def normalize_beat(raw: dict[str, Any], *, usable_claim_ids: set[str], index: int) -> dict[str, Any] | None:
    narration = (raw.get("narration") or raw.get("text") or "").strip()
    if not narration:
        return None
    role = str(raw.get("beat_role") or raw.get("role") or "setup").strip().lower()
    if role not in BEAT_ROLES:
        role = "transition" if not (raw.get("claim_ids") or raw.get("claims")) else "evidence"

    claim_ids: list[str] = []
    for cid in raw.get("claim_ids") or raw.get("claims") or []:
        sid = str(cid).strip()
        if sid in usable_claim_ids and sid not in claim_ids:
            claim_ids.append(sid)

    # Fact-ish roles must keep at least one claim when model cited unknown ones — drop bad ids already.
    # Framing/transition may have empty claim_ids.
    if role not in {"transition", "hook"} and not claim_ids:
        # Keep as transition so we don't invent ungrounded evidence beats
        role = "transition"

    try:
        seconds = int(float(raw.get("approx_seconds") or raw.get("seconds") or 15))
    except (TypeError, ValueError):
        seconds = 15
    seconds = max(BEAT_SECONDS_MIN, min(BEAT_SECONDS_MAX, seconds))

    return {
        "id": str(raw.get("id") or f"b{index + 1}"),
        "chapter_id": str(raw.get("chapter_id") or "")[:64] or None,
        "chapter_title": (raw.get("chapter_title") or "")[:200] or None,
        "narration": narration[:BEAT_NARRATION_MAX_CHARS],
        "approx_seconds": seconds,
        "claim_ids": claim_ids,
        "beat_role": role,
    }


def normalize_titles(raw: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in raw or []:
        if isinstance(item, str) and item.strip():
            out.append({"title": item.strip()[:120], "rationale": None})
        elif isinstance(item, dict):
            title = (item.get("title") or item.get("text") or "").strip()
            if title:
                out.append(
                    {
                        "title": title[:120],
                        "rationale": (item.get("rationale") or item.get("why") or None),
                    }
                )
    return out[:12]


def normalize_thumbs(raw: list[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in raw or []:
        if isinstance(item, str) and item.strip():
            out.append({"concept": item.strip()[:500], "text_overlay": None, "mood": None})
        elif isinstance(item, dict):
            concept = (item.get("concept") or item.get("description") or item.get("text") or "").strip()
            if concept:
                out.append(
                    {
                        "concept": concept[:500],
                        "text_overlay": (item.get("text_overlay") or item.get("overlay") or None),
                        "mood": item.get("mood"),
                    }
                )
    return out[:8]


def _word_count(beats: list[dict[str, Any]]) -> int:
    text = " ".join(b.get("narration") or "" for b in beats)
    return len(re.findall(r"\b\w+\b", text))


def enqueue_script_generation(db: Session, workspace_id: str, project_id: str) -> IngestionJob:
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
    if project.status not in _SCRIPT_ELIGIBLE:
        raise ValueError("Project must be approved for script before generating")

    from app.production.constants import (
        CLAIM_SUPERSEDED,
        FRESH_STATUS_CURRENT,
        FRESH_STATUS_SUPERSEDED,
        TIME_SENSITIVE_FRESHNESS_CLASSES,
    )
    from app.production.freshness import claim_is_script_fresh

    claims = (
        db.query(ProductionClaim)
        .filter(
            ProductionClaim.project_id == project_id,
            ProductionClaim.workspace_id == workspace_id,
            ProductionClaim.script_usable.is_(True),
        )
        .all()
    )
    usable = [c for c in claims if claim_is_script_fresh(c)]
    if len(usable) < 1:
        stale = (
            db.query(ProductionClaim)
            .filter(
                ProductionClaim.project_id == project_id,
                ProductionClaim.freshness_class.in_(tuple(TIME_SENSITIVE_FRESHNESS_CLASSES)),
                ProductionClaim.status != CLAIM_SUPERSEDED,
                ProductionClaim.freshness_status != FRESH_STATUS_SUPERSEDED,
                ProductionClaim.freshness_status != FRESH_STATUS_CURRENT,
            )
            .count()
        )
        raise ValueError(
            "No fresh script-usable claims. "
            f"Run Revalidate Claims first ({stale} time-sensitive claim(s) not current)."
        )

    assert_can_enqueue_job(db, workspace_id)
    existing = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.job_type.in_(("generate_script", "revise_script")),
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return existing

    job = IngestionJob(
        id=new_id(),
        job_type="generate_script",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref=project_id,
        provider="production",
        progress={"stage": "queued", "project_id": project_id},
    )
    project.script_status = SCRIPT_STATUS_GENERATING
    project.status = PROJECT_STATUS_SCRIPTING
    project.current_stage = "8b"
    project.error = None
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def enqueue_script_editorial_revise(
    db: Session,
    workspace_id: str,
    project_id: str,
    *,
    revision_notes: str,
    base_revision_id: str | None = None,
) -> IngestionJob:
    """Queue a surgical editorial revise against the current (or specified) script revision."""
    settings = get_settings()
    if not settings.openai_api_key.strip():
        raise RuntimeError("OPENAI_API_KEY is not set")

    notes = (revision_notes or "").strip()
    if len(notes) < 8:
        raise ValueError("Revision notes are required (describe what to change)")
    if len(notes) > EDITORIAL_NOTES_MAX_CHARS:
        raise ValueError(f"Revision notes max {EDITORIAL_NOTES_MAX_CHARS} characters")

    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise ValueError("Project not found")
    if project.status not in _SCRIPT_ELIGIBLE and project.script_status not in {
        SCRIPT_STATUS_READY,
        SCRIPT_STATUS_APPROVED,
        SCRIPT_STATUS_FAILED,
    }:
        raise ValueError("Approve for Script / generate a script before revising")

    from app.production.freshness import claim_is_script_fresh

    claims = (
        db.query(ProductionClaim)
        .filter(
            ProductionClaim.project_id == project_id,
            ProductionClaim.workspace_id == workspace_id,
            ProductionClaim.script_usable.is_(True),
        )
        .all()
    )
    usable = [c for c in claims if claim_is_script_fresh(c)]
    if len(usable) < 1:
        raise ValueError("No fresh script-usable claims — fix Claims in 8A first")

    base = None
    if base_revision_id:
        base = (
            db.query(ProductionScriptRevision)
            .filter(
                ProductionScriptRevision.id == base_revision_id,
                ProductionScriptRevision.project_id == project_id,
                ProductionScriptRevision.workspace_id == workspace_id,
            )
            .first()
        )
        if not base:
            raise ValueError("Base script revision not found")
    elif project.active_script_revision_id:
        base = (
            db.query(ProductionScriptRevision)
            .filter(ProductionScriptRevision.id == project.active_script_revision_id)
            .first()
        )
    if not base:
        base = (
            db.query(ProductionScriptRevision)
            .filter(
                ProductionScriptRevision.project_id == project_id,
                ProductionScriptRevision.workspace_id == workspace_id,
            )
            .order_by(ProductionScriptRevision.revision_number.desc())
            .first()
        )
    if not base or not (base.beats_json or []):
        raise ValueError("Generate a script first — nothing to revise yet")

    assert_can_enqueue_job(db, workspace_id)
    existing = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.job_type.in_(("generate_script", "revise_script")),
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return existing

    from app.production.script_revise import REVISE_STAGE_LABELS

    job = IngestionJob(
        id=new_id(),
        job_type="revise_script",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref=project_id,
        provider="production",
        progress={
            "stage": "queued",
            "label": REVISE_STAGE_LABELS["queued"],
            "project_id": project_id,
            "mode": "editorial_revise",
            "revision_notes": notes,
            "base_revision_id": base.id,
            "base_revision_number": base.revision_number,
        },
    )
    project.script_status = SCRIPT_STATUS_GENERATING
    project.status = PROJECT_STATUS_SCRIPTING
    project.current_stage = "8b"
    project.error = None
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def get_latest_revision(
    db: Session, workspace_id: str, project_id: str
) -> ProductionScriptRevision | None:
    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        return None
    if project.active_script_revision_id:
        active = (
            db.query(ProductionScriptRevision)
            .filter(
                ProductionScriptRevision.id == project.active_script_revision_id,
                ProductionScriptRevision.workspace_id == workspace_id,
            )
            .first()
        )
        if active:
            return active
    return (
        db.query(ProductionScriptRevision)
        .filter(
            ProductionScriptRevision.project_id == project_id,
            ProductionScriptRevision.workspace_id == workspace_id,
        )
        .order_by(ProductionScriptRevision.revision_number.desc())
        .first()
    )


def list_revisions(
    db: Session, workspace_id: str, project_id: str
) -> list[ProductionScriptRevision]:
    return (
        db.query(ProductionScriptRevision)
        .filter(
            ProductionScriptRevision.project_id == project_id,
            ProductionScriptRevision.workspace_id == workspace_id,
        )
        .order_by(ProductionScriptRevision.revision_number.desc())
        .all()
    )


def patch_script_revision(
    db: Session,
    workspace_id: str,
    project_id: str,
    *,
    beats: list[dict[str, Any]] | None = None,
    selected_title_index: int | None = None,
    selected_thumb_index: int | None = None,
    set_title: bool = False,
    set_thumb: bool = False,
) -> ProductionScriptRevision:
    rev = get_latest_revision(db, workspace_id, project_id)
    if not rev:
        raise ValueError("No script revision found")
    if rev.status == REVISION_APPROVED and beats is not None:
        raise ValueError("Cannot edit beats on an approved revision — generate a new one")

    usable_ids = {
        c.id
        for c in db.query(ProductionClaim)
        .filter(
            ProductionClaim.project_id == project_id,
            ProductionClaim.script_usable.is_(True),
        )
        .all()
    }

    if beats is not None:
        normalized = []
        for i, raw in enumerate(beats):
            if not isinstance(raw, dict):
                continue
            b = normalize_beat(raw, usable_claim_ids=usable_ids, index=i)
            if b:
                normalized.append(b)
        rev.beats_json = normalized
        rev.word_count = _word_count(normalized)
        rev.approx_duration_seconds = sum(int(b.get("approx_seconds") or 0) for b in normalized)

    if set_title:
        if selected_title_index is not None:
            n = len(rev.title_options_json or [])
            if selected_title_index < 0 or selected_title_index >= n:
                raise ValueError("selected_title_index out of range")
        rev.selected_title_index = selected_title_index

    if set_thumb:
        if selected_thumb_index is not None:
            n = len(rev.thumbnail_concepts_json or [])
            if selected_thumb_index < 0 or selected_thumb_index >= n:
                raise ValueError("selected_thumb_index out of range")
        rev.selected_thumb_index = selected_thumb_index

    db.commit()
    db.refresh(rev)
    return rev


def approve_script_revision(
    db: Session, workspace_id: str, project_id: str
) -> ProductionProject:
    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise ValueError("Project not found")
    if project.script_status not in {SCRIPT_STATUS_READY, SCRIPT_STATUS_APPROVED}:
        raise ValueError("Script must be ready before approval")

    rev = get_latest_revision(db, workspace_id, project_id)
    if not rev or not (rev.beats_json or []):
        raise ValueError("No script revision ready to approve")

    # Supersede older approved
    older = (
        db.query(ProductionScriptRevision)
        .filter(
            ProductionScriptRevision.project_id == project_id,
            ProductionScriptRevision.status == REVISION_APPROVED,
            ProductionScriptRevision.id != rev.id,
        )
        .all()
    )
    for o in older:
        o.status = REVISION_SUPERSEDED

    rev.status = REVISION_APPROVED
    project.active_script_revision_id = rev.id
    project.script_status = SCRIPT_STATUS_APPROVED
    project.status = PROJECT_STATUS_SCRIPT_APPROVED
    project.current_stage = "8b"
    db.commit()
    db.refresh(project)
    return project


def run_generate_script_job(db: Session, job: IngestionJob) -> None:
    """Phase 8B long-form multi-pass script engine (replaces one-shot writer)."""
    from app.production.script_pipeline import (
        STAGE_LABELS,
        fail_script_job,
        run_longform_script_pipeline,
    )

    project_id = job.input_ref
    if not project_id:
        job.status = "failed"
        job.error = "generate_script missing project id"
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
    project.status = PROJECT_STATUS_SCRIPTING
    project.script_status = SCRIPT_STATUS_GENERATING
    project.current_stage = "8b"
    project.error = None
    progress: dict[str, Any] = {
        "stage": "architect",
        "project_id": project_id,
        "label": STAGE_LABELS.get("architect", "Story architect…"),
    }
    job.progress = progress
    db.commit()

    try:
        run_longform_script_pipeline(db, job, project)
    except Exception as exc:
        fail_script_job(db, job, project, progress, exc)
