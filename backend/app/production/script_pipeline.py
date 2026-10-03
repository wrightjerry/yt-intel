"""Phase 8B long-form multi-pass script pipeline orchestration."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.comments.claude import ClaudeClient
from app.config import Settings, get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import IngestionJob, ProductionClaim, ProductionProject, ProductionScriptRevision
from app.production.constants import (
    PROJECT_STATUS_APPROVED_SCRIPT,
    PROJECT_STATUS_SCRIPT_READY,
    PROJECT_STATUS_SCRIPTING,
    PROMPT_SCRIPT_ARCHITECT,
    PROMPT_SCRIPT_BEATS,
    PROMPT_SCRIPT_CHAPTER,
    PROMPT_SCRIPT_CLAIM_CHECK,
    PROMPT_SCRIPT_CRITIC,
    PROMPT_SCRIPT_ORIGINALITY,
    PROMPT_SCRIPT_PACKAGE,
    PROMPT_SCRIPT_RETENTION_EDIT,
    PROMPT_SCRIPT_REVISE,
    PROMPT_SCRIPT_STORY_EDIT,
    PROMPT_SCRIPT_TITLES,
    PROMPT_SCRIPT_VOICE,
    REVISION_DRAFT,
    SCRIPT_STATUS_FAILED,
    SCRIPT_STATUS_GENERATING,
    SCRIPT_STATUS_READY,
)
from app.production.duration import duration_report, estimate_seconds
from app.production.openai_client import OpenAIClient
from app.production.script import ensure_unique_beat_ids
from app.production.script_passes.architect import run_architect
from app.production.script_passes.beats import run_beat_sheet
from app.production.script_passes.chapters import write_all_chapters, write_titles_thumbs
from app.production.script_passes.checks import (
    run_claim_check,
    run_originality_check,
    run_voice_rhythm,
)
from app.production.script_passes.critic import run_critic, run_targeted_revision
from app.production.script_passes.editors import run_retention_edit, run_story_edit
from app.production.script_passes.helpers import narration_word_count

log = get_logger("production.script_pipeline")

ProgressCb = Callable[[dict[str, Any]], None]

STAGE_LABELS: dict[str, str] = {
    "queued": "Queued…",
    "architect": "Story architect — building skeleton…",
    "beats": "Beat sheet — timing the documentary…",
    "chapters": "Writing chapters…",
    "titles": "Titles & thumbnail concepts…",
    "story_edit": "Story editor — cutting weak spots…",
    "retention_edit": "Retention editor…",
    "critic": "Independent critic (Claude)…",
    "revise": "Applying critic revisions…",
    "claim_check": "Claim / factuality check…",
    "originality": "Originality check…",
    "voice_rhythm": "Voice & rhythm polish…",
    "duration": "Duration check…",
    "done": "Done",
    "failed": "Failed",
}


def _strip_private(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not str(k).startswith("_")}


def run_longform_script_pipeline(
    db: Session,
    job: IngestionJob,
    project: ProductionProject,
    *,
    settings: Settings | None = None,
    openai_client: OpenAIClient | None = None,
    critic_client: ClaudeClient | None = None,
) -> ProductionScriptRevision:
    """Execute multi-pass script generation; persist revision + pipeline artifacts."""
    settings = settings or get_settings()
    project_id = project.id
    owns_openai = openai_client is None
    owns_critic = critic_client is None
    client = openai_client or OpenAIClient(settings=settings)
    critic: ClaudeClient | None = critic_client
    if critic is None and (settings.anthropic_api_key or "").strip():
        critic = ClaudeClient(settings=settings)

    progress: dict[str, Any] = {"stage": "architect", "project_id": project_id}
    pipeline: dict[str, Any] = {"version": "longform_v1", "stages": []}

    def commit_progress(stage: str, **extra: Any) -> None:
        progress["stage"] = stage
        progress["label"] = STAGE_LABELS.get(stage, stage)
        progress.update(extra)
        if stage == "chapters" and extra.get("chapter") and extra.get("total"):
            progress["label"] = (
                f"Writing chapter {extra['chapter']} of {extra['total']}…"
            )
        job.progress = dict(progress)
        db.commit()

    try:
        claims = (
            db.query(ProductionClaim)
            .filter(
                ProductionClaim.project_id == project.id,
                ProductionClaim.script_usable.is_(True),
            )
            .order_by(ProductionClaim.sort_order.asc())
            .all()
        )
        from app.production.freshness import claim_is_script_fresh

        claims = [c for c in claims if claim_is_script_fresh(c)]
        if not claims:
            raise RuntimeError(
                "No fresh script-usable claims available — run Revalidate Claims in 8A first"
            )
        usable_ids = {c.id for c in claims}
        claim_payload = [
            {
                "id": c.id,
                "claim_text": c.claim_text,
                "status": c.status,
                "confidence": c.confidence,
            }
            for c in claims
        ]

        # --- 1. Story Architect ---
        commit_progress("architect")
        architect = run_architect(
            client=client,
            settings=settings,
            project_title=project.title_snapshot,
            original_angle=project.original_angle_text,
            creative_brief=project.creative_brief_json,
            story_architecture_8a=project.story_architecture_json,
            competitor_analysis=project.competitor_analysis_json,
            claims=claim_payload,
        )
        pipeline["architect"] = _strip_private(architect)
        pipeline["stages"].append("architect")

        # --- 2. Beat sheet ---
        commit_progress("beats")
        beat_sheet = run_beat_sheet(
            client=client,
            settings=settings,
            architect=architect,
            claims=claim_payload,
            project_title=project.title_snapshot,
        )
        pipeline["beat_sheet"] = _strip_private(beat_sheet)
        pipeline["stages"].append("beats")

        # --- 3. Chapters ---
        def on_chapter(n: int, total: int, chapter_id: Any) -> None:
            commit_progress("chapters", chapter=n, total=total, chapter_id=chapter_id)

        commit_progress("chapters", chapter=0, total=0)
        beats = write_all_chapters(
            client=client,
            settings=settings,
            architect=architect,
            beat_sheet=beat_sheet,
            all_claims=claim_payload,
            project_title=project.title_snapshot,
            on_chapter=on_chapter,
        )
        if len(beats) < 8:
            raise RuntimeError("Chapter writing returned too few beats")
        pipeline["stages"].append("chapters")

        # --- 4. Titles / thumbs ---
        commit_progress("titles")
        titles, thumbs = write_titles_thumbs(
            client=client,
            settings=settings,
            architect=architect,
            project_title=project.title_snapshot,
            beats=beats,
        )
        pipeline["stages"].append("titles")

        # --- 5. Story edit ---
        commit_progress("story_edit")
        beats, story_report = run_story_edit(
            client=client,
            settings=settings,
            architect=architect,
            beats=beats,
            usable_claim_ids=usable_ids,
        )
        pipeline["story_edit"] = _strip_private(story_report)
        pipeline["stages"].append("story_edit")

        # --- 6. Retention edit ---
        commit_progress("retention_edit")
        beats, retention_report = run_retention_edit(
            client=client,
            settings=settings,
            beats=beats,
            usable_claim_ids=usable_ids,
        )
        pipeline["retention_edit"] = _strip_private(retention_report)
        pipeline["stages"].append("retention_edit")

        # --- 7. Claude critic + revision ---
        commit_progress("critic")
        critic_report = run_critic(
            critic_client=critic,
            settings=settings,
            beats=beats,
            architect=architect,
            competitor_analysis=project.competitor_analysis_json,
        )
        pipeline["critic"] = critic_report
        pipeline["stages"].append("critic")

        commit_progress("revise")
        beats, revise_report = run_targeted_revision(
            client=client,
            settings=settings,
            beats=beats,
            critic_report=critic_report,
            usable_claim_ids=usable_ids,
        )
        pipeline["revise"] = revise_report
        pipeline["stages"].append("revise")

        # --- 8. Claim check ---
        commit_progress("claim_check")
        claim_report = run_claim_check(
            client=client,
            settings=settings,
            beats=beats,
            claims=claim_payload,
        )
        pipeline["claim_check"] = _strip_private(claim_report)
        pipeline["stages"].append("claim_check")
        if claim_report.get("blocked"):
            # Soft block for v1: keep script but flag — human must review before approve UX
            pipeline["approval_blockers"] = ["UNSUPPORTED_CLAIMS"]
        else:
            pipeline["approval_blockers"] = []

        # --- 9. Originality ---
        commit_progress("originality")
        originality = run_originality_check(
            client=client,
            settings=settings,
            beats=beats,
            competitor_analysis=project.competitor_analysis_json,
            architect=architect,
        )
        pipeline["originality"] = originality
        pipeline["stages"].append("originality")

        # --- 10. Voice / rhythm ---
        commit_progress("voice_rhythm")
        beats, voice_report = run_voice_rhythm(
            client=client,
            settings=settings,
            beats=beats,
            usable_claim_ids=usable_ids,
        )
        pipeline["voice_rhythm"] = _strip_private(voice_report)
        pipeline["stages"].append("voice_rhythm")

        # --- 11. Duration ---
        commit_progress("duration")
        wc = narration_word_count(beats)
        rec_minutes = float(
            architect.get("recommended_duration_minutes")
            or settings.script_default_target_minutes
        )
        shorter_justified = False
        shorter_rationale = None
        est_min = wc / max(1.0, float(settings.narrator_wpm))
        if est_min < float(settings.script_duration_min_minutes):
            # Hard floor — do not justify below min. Architect should have aimed >= floor.
            shorter_justified = False
            shorter_rationale = None

        dur = duration_report(
            word_count=wc,
            narrator_wpm=settings.narrator_wpm,
            target_minutes=rec_minutes,
            duration_min_minutes=settings.script_duration_min_minutes,
            duration_max_minutes=settings.script_duration_max_minutes,
            shorter_runtime_justified=shorter_justified,
            shorter_rationale=shorter_rationale,
        )
        # Prefer WPM-based estimate for approx_duration_seconds (more accurate than beat sums)
        approx_secs = dur["estimated_seconds"] or estimate_seconds(wc, settings.narrator_wpm)
        pipeline["duration"] = dur
        pipeline["stages"].append("duration")
        pipeline["summary"] = {
            "recommended_duration_minutes": rec_minutes,
            "word_count": wc,
            "estimated_minutes": dur["estimated_minutes"],
            "beat_count": len(beats),
            "chapter_count": len({b.get("chapter_id") for b in beats}),
            "flags": dur.get("flags") or [],
            "approval_blockers": pipeline.get("approval_blockers") or [],
            "critic_skipped": bool(critic_report.get("skipped")),
            "originality_status": originality.get("status"),
        }

        beats = ensure_unique_beat_ids(beats)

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
            beats_json=beats,
            title_options_json=titles,
            thumbnail_concepts_json=thumbs,
            selected_title_index=0 if titles else None,
            selected_thumb_index=0 if thumbs else None,
            word_count=wc,
            approx_duration_seconds=int(approx_secs),
            model=settings.production_llm_model,
            prompt_versions_json={
                "pipeline": "longform_v1",
                "model": settings.production_llm_model,
                "critic_model": settings.critic_llm_model if not critic_report.get("skipped") else None,
                "architect": PROMPT_SCRIPT_ARCHITECT,
                "beats": PROMPT_SCRIPT_BEATS,
                "chapter": PROMPT_SCRIPT_CHAPTER,
                "story_edit": PROMPT_SCRIPT_STORY_EDIT,
                "retention_edit": PROMPT_SCRIPT_RETENTION_EDIT,
                "critic": PROMPT_SCRIPT_CRITIC,
                "revise": PROMPT_SCRIPT_REVISE,
                "claim_check": PROMPT_SCRIPT_CLAIM_CHECK,
                "originality": PROMPT_SCRIPT_ORIGINALITY,
                "voice": PROMPT_SCRIPT_VOICE,
                "titles": PROMPT_SCRIPT_TITLES,
                # legacy key kept for UI compatibility
                "script_package": PROMPT_SCRIPT_PACKAGE,
            },
            script_pipeline_json=pipeline,
        )
        db.add(rev)
        project.script_status = SCRIPT_STATUS_READY
        project.status = PROJECT_STATUS_SCRIPT_READY
        project.error = None
        progress["stage"] = "done"
        progress["revision_id"] = rev.id
        progress["word_count"] = wc
        progress["estimated_minutes"] = dur["estimated_minutes"]
        job.progress = progress
        job.item_count = len(beats)
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        db.commit()
        db.refresh(rev)
        return rev
    except Exception:
        raise
    finally:
        if owns_openai:
            client.close()
        if owns_critic and critic is not None:
            critic.close()


def fail_script_job(
    db: Session,
    job: IngestionJob,
    project: ProductionProject,
    progress: dict[str, Any],
    exc: BaseException,
) -> None:
    log.exception("generate_script_failed", project_id=project.id)
    project.script_status = SCRIPT_STATUS_FAILED
    if project.status == PROJECT_STATUS_SCRIPTING:
        project.status = PROJECT_STATUS_APPROVED_SCRIPT
    project.error = str(exc)[:2000]
    job.status = "failed"
    job.error = str(exc)[:2000]
    job.finished_at = now_utc()
    job.progress = {**progress, "stage": "failed"}
    db.commit()
