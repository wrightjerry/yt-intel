"""Editorial revise pipeline — surgical pass on an existing script revision."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import IngestionJob, ProductionClaim, ProductionProject, ProductionScriptRevision
from app.production.constants import (
    EDITORIAL_NOTES_MAX_CHARS,
    PROJECT_STATUS_APPROVED_SCRIPT,
    PROJECT_STATUS_SCRIPT_READY,
    PROJECT_STATUS_SCRIPTING,
    PROMPT_SCRIPT_EDITORIAL_REVISE,
    REVISION_DRAFT,
    SCRIPT_STATUS_FAILED,
    SCRIPT_STATUS_GENERATING,
    SCRIPT_STATUS_READY,
)
from app.production.duration import duration_report, estimate_seconds
from app.production.openai_client import OpenAIClient
from app.production.script import ensure_unique_beat_ids, normalize_beat, normalize_titles
from app.production.script_passes.editorial_revise import run_editorial_revise
from app.production.script_passes.helpers import narration_word_count
from app.production.script_pipeline import STAGE_LABELS, _strip_private, fail_script_job

log = get_logger("production.script_revise")


def merge_editorial_beats(
    base_beats: list[dict[str, Any]],
    revised_raw: list[Any],
    *,
    removed_beat_ids: list[Any] | None = None,
) -> list[dict[str, Any]]:
    """Merge a full or partial editorial revise result onto the base beat list.

    Models often return only the changed beats for surgical notes. Overlay by beat
    ``id`` (or by index when ids are missing) and honor ``removed_beat_ids``.
    """
    base = [dict(b) for b in base_beats if isinstance(b, dict)]
    if not base:
        return [dict(b) for b in revised_raw if isinstance(b, dict)]

    revised = [dict(b) for b in revised_raw if isinstance(b, dict)]
    if not revised:
        return base

    removed = {
        str(x).strip()
        for x in (removed_beat_ids or [])
        if x is not None and str(x).strip()
    }

    # Full (or near-full) replacement when the model returns most of the script.
    if len(revised) >= max(4, int(len(base) * 0.6)):
        out = [b for b in revised if str(b.get("id") or "").strip() not in removed]
        return out or base

    by_id = {
        str(b.get("id")).strip(): b
        for b in revised
        if b.get("id") is not None and str(b.get("id")).strip()
    }
    # Fallback: positional overlays when ids are missing but counts match a subset
    # of leading beats (rare). Prefer id merge.
    out: list[dict[str, Any]] = []
    for i, b in enumerate(base):
        bid = str(b.get("id") or "").strip()
        if bid and bid in removed:
            continue
        if bid and bid in by_id:
            merged = dict(b)
            merged.update(by_id[bid])
            # Keep stable id from base
            merged["id"] = bid
            out.append(merged)
        else:
            out.append(dict(b))

    # Append genuinely new beats (new ids not in base)
    base_ids = {str(b.get("id") or "").strip() for b in base if b.get("id")}
    for bid, b in by_id.items():
        if bid and bid not in base_ids and bid not in removed:
            out.append(dict(b))
    return out or base


REVISE_STAGE_LABELS: dict[str, str] = {
    **STAGE_LABELS,
    "queued": "Queued editorial revise…",
    "load": "Loading current script + claims…",
    "editorial": "Applying revision notes (surgical)…",
    "normalize": "Normalizing beats + claim links…",
    "duration": "Duration check…",
    "done": "Revise complete",
    "failed": "Revise failed",
}


def run_editorial_revise_pipeline(
    db: Session,
    job: IngestionJob,
    project: ProductionProject,
    *,
    settings: Settings | None = None,
    openai_client: OpenAIClient | None = None,
) -> ProductionScriptRevision:
    settings = settings or get_settings()
    owns = openai_client is None
    client = openai_client or OpenAIClient(settings=settings)
    progress: dict[str, Any] = dict(job.progress or {})
    notes = str(progress.get("revision_notes") or "").strip()[:EDITORIAL_NOTES_MAX_CHARS]
    base_revision_id = progress.get("base_revision_id")

    def commit_progress(stage: str, **extra: Any) -> None:
        progress["stage"] = stage
        progress["label"] = REVISE_STAGE_LABELS.get(stage, stage)
        progress.update(extra)
        job.progress = dict(progress)
        db.commit()

    try:
        if len(notes) < 8:
            raise RuntimeError("Missing revision notes")

        commit_progress("load")
        base: ProductionScriptRevision | None = None
        if base_revision_id:
            base = (
                db.query(ProductionScriptRevision)
                .filter(
                    ProductionScriptRevision.id == str(base_revision_id),
                    ProductionScriptRevision.project_id == project.id,
                )
                .first()
            )
        if not base and project.active_script_revision_id:
            base = (
                db.query(ProductionScriptRevision)
                .filter(ProductionScriptRevision.id == project.active_script_revision_id)
                .first()
            )
        if not base:
            base = (
                db.query(ProductionScriptRevision)
                .filter(ProductionScriptRevision.project_id == project.id)
                .order_by(ProductionScriptRevision.revision_number.desc())
                .first()
            )
        if not base or not (base.beats_json or []):
            raise RuntimeError("No script revision to revise — Generate Script first")

        from app.production.freshness import claim_is_script_fresh

        claims = (
            db.query(ProductionClaim)
            .filter(
                ProductionClaim.project_id == project.id,
                ProductionClaim.script_usable.is_(True),
            )
            .order_by(ProductionClaim.sort_order.asc())
            .all()
        )
        claims = [c for c in claims if claim_is_script_fresh(c)]
        if not claims:
            raise RuntimeError(
                "No fresh script-usable claims — fix Claims in 8A before revising"
            )
        usable_ids = {c.id for c in claims}
        claim_payload = [
            {
                "id": c.id,
                "claim_text": c.claim_text,
                "status": c.status,
                "confidence": c.confidence,
                "freshness_status": c.freshness_status,
            }
            for c in claims
        ]

        commit_progress(
            "editorial",
            base_revision_id=base.id,
            base_revision_number=base.revision_number,
            beat_count=len(base.beats_json or []),
        )
        raw = run_editorial_revise(
            client=client,
            settings=settings,
            project_title=project.title_snapshot,
            revision_notes=notes,
            beats=list(base.beats_json or []),
            claims=claim_payload,
            creative_brief=project.creative_brief_json,
            titles=list(base.title_options_json or []),
        )

        commit_progress("normalize")
        revised_raw = raw.get("beats") or []
        if not isinstance(revised_raw, list):
            raise RuntimeError("Editorial revise returned invalid beats payload")
        removed_ids = raw.get("removed_beat_ids") if isinstance(raw.get("removed_beat_ids"), list) else []
        merged_raw = merge_editorial_beats(
            list(base.beats_json or []),
            revised_raw,
            removed_beat_ids=removed_ids,
        )
        if len(merged_raw) < 4:
            raise RuntimeError("Editorial revise returned too few beats")

        normalized: list[dict[str, Any]] = []
        for i, item in enumerate(merged_raw):
            if not isinstance(item, dict):
                continue
            nb = normalize_beat(item, usable_claim_ids=usable_ids, index=i)
            if not nb:
                continue
            # Preserve explicit story_type metadata when present
            st = str(item.get("story_type") or "").strip().upper()
            if st in {"REAL", "COMPOSITE", "HYPOTHETICAL"}:
                nb["story_type"] = st
            normalized.append(nb)
        if len(normalized) < 4:
            raise RuntimeError("Editorial revise produced no usable narration beats")
        normalized = ensure_unique_beat_ids(normalized)

        titles = normalize_titles(list(base.title_options_json or []))
        thumbs = list(base.thumbnail_concepts_json or [])

        commit_progress("duration")
        wc = narration_word_count(normalized)
        wpm = float(settings.narrator_wpm)
        prior_target = None
        prior_pipe = base.script_pipeline_json or {}
        if isinstance(prior_pipe, dict):
            summary = prior_pipe.get("summary") or {}
            if isinstance(summary, dict):
                prior_target = summary.get("recommended_duration_minutes")
            architect = prior_pipe.get("architect") or {}
            if prior_target is None and isinstance(architect, dict):
                prior_target = architect.get("recommended_duration_minutes")
        rec_minutes = float(prior_target or settings.script_default_target_minutes)
        rec_minutes = max(
            float(settings.script_duration_min_minutes),
            min(float(settings.script_duration_max_minutes), rec_minutes),
        )
        dur = duration_report(
            word_count=wc,
            narrator_wpm=wpm,
            target_minutes=rec_minutes,
            duration_min_minutes=settings.script_duration_min_minutes,
            duration_max_minutes=settings.script_duration_max_minutes,
        )
        approx_secs = dur["estimated_seconds"] or estimate_seconds(wc, wpm)

        # Carry forward prior pipeline, attach editorial layer
        pipeline = dict(prior_pipe) if isinstance(prior_pipe, dict) else {}
        stages = list(pipeline.get("stages") or [])
        stages.append("editorial_revise")
        pipeline["version"] = pipeline.get("version") or "longform_v1"
        pipeline["stages"] = stages
        pipeline["editorial_revise"] = {
            **_strip_private(raw),
            "base_revision_id": base.id,
            "base_revision_number": base.revision_number,
            "notes": notes[:4000],
        }
        pipeline["duration"] = dur
        pipeline["summary"] = {
            **(pipeline.get("summary") if isinstance(pipeline.get("summary"), dict) else {}),
            "recommended_duration_minutes": rec_minutes,
            "word_count": wc,
            "estimated_minutes": dur["estimated_minutes"],
            "beat_count": len(normalized),
            "chapter_count": len({b.get("chapter_id") for b in normalized if b.get("chapter_id")}),
            "flags": dur.get("flags") or [],
            "editorial_revise": True,
            "change_log_count": len(raw.get("change_log") or [])
            if isinstance(raw.get("change_log"), list)
            else 0,
            "unresolved_requests": raw.get("unresolved_requests") or [],
        }

        max_rev = (
            db.query(func.coalesce(func.max(ProductionScriptRevision.revision_number), 0))
            .filter(ProductionScriptRevision.project_id == project.id)
            .scalar()
        )
        next_num = int(max_rev or 0) + 1
        rev = ProductionScriptRevision(
            id=new_id(),
            workspace_id=project.workspace_id,
            project_id=project.id,
            revision_number=next_num,
            status=REVISION_DRAFT,
            beats_json=normalized,
            title_options_json=titles,
            thumbnail_concepts_json=thumbs,
            selected_title_index=base.selected_title_index,
            selected_thumb_index=base.selected_thumb_index,
            word_count=wc,
            approx_duration_seconds=int(approx_secs),
            model=settings.production_llm_model,
            prompt_versions_json={
                **(base.prompt_versions_json or {}),
                "editorial_revise": PROMPT_SCRIPT_EDITORIAL_REVISE,
                "pipeline": "editorial_revise_v1",
                "model": settings.production_llm_model,
            },
            script_pipeline_json=pipeline,
        )
        db.add(rev)
        project.active_script_revision_id = rev.id
        project.script_status = SCRIPT_STATUS_READY
        project.status = PROJECT_STATUS_SCRIPT_READY
        project.error = None
        commit_progress(
            "done",
            revision_id=rev.id,
            word_count=wc,
            estimated_minutes=dur["estimated_minutes"],
            change_log_count=pipeline["summary"].get("change_log_count"),
        )
        job.item_count = len(normalized)
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        db.commit()
        db.refresh(rev)
        return rev
    except Exception:
        raise
    finally:
        if owns:
            client.close()


def run_revise_script_job(db: Session, job: IngestionJob) -> None:
    project_id = job.input_ref
    if not project_id:
        job.status = "failed"
        job.error = "revise_script missing project id"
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
    progress = dict(job.progress or {})
    progress.update(
        {
            "stage": "load",
            "label": REVISE_STAGE_LABELS["load"],
            "project_id": project_id,
            "mode": "editorial_revise",
        }
    )
    job.progress = progress
    db.commit()

    try:
        run_editorial_revise_pipeline(db, job, project)
    except Exception as exc:
        fail_script_job(db, job, project, progress, exc)
