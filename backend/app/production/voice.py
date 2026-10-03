"""Phase 8C voice generation — ElevenLabs per-beat audio."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job
from app.config import get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import (
    IngestionJob,
    ProductionAudioAsset,
    ProductionProject,
    ProductionScriptRevision,
    ProductionVoiceRun,
)
from app.production.constants import (
    PROJECT_STATUS_SCRIPT_APPROVED,
    PROJECT_STATUS_VOICE_APPROVED,
    PROJECT_STATUS_VOICE_READY,
    PROJECT_STATUS_VOICING,
    VOICE_RUN_APPROVED,
    VOICE_RUN_DRAFT,
    VOICE_RUN_SUPERSEDED,
    VOICE_STATUS_APPROVED,
    VOICE_STATUS_FAILED,
    VOICE_STATUS_GENERATING,
    VOICE_STATUS_READY,
)
from app.production.elevenlabs_client import ElevenLabsClient, estimate_duration_ms

log = get_logger("production.voice")

_VOICE_ELIGIBLE = frozenset(
    {
        PROJECT_STATUS_SCRIPT_APPROVED,
        PROJECT_STATUS_VOICING,
        PROJECT_STATUS_VOICE_READY,
        PROJECT_STATUS_VOICE_APPROVED,
        # Legacy Phase 8D statuses (feature removed; keep unlock for old rows)
        "assembling",
        "assemble_ready",
        "assemble_approved",
    }
)


def _storage_root() -> Path:
    settings = get_settings()
    root = Path(settings.production_storage_dir)
    if not root.is_absolute():
        # backend/ working directory when running uvicorn
        root = Path.cwd() / root
    root.mkdir(parents=True, exist_ok=True)
    return root


def enqueue_voice_generation(db: Session, workspace_id: str, project_id: str) -> IngestionJob:
    settings = get_settings()
    if not settings.elevenlabs_api_key.strip():
        raise RuntimeError("ELEVENLABS_API_KEY is not set")
    if not settings.elevenlabs_voice_id.strip():
        raise RuntimeError("ELEVENLABS_VOICE_ID is not set")

    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise ValueError("Project not found")
    if project.status not in _VOICE_ELIGIBLE:
        raise ValueError("Project must be script_approved before generating voice")
    if not project.active_script_revision_id:
        raise ValueError("No active script revision — Approve Script first")

    rev = (
        db.query(ProductionScriptRevision)
        .filter(
            ProductionScriptRevision.id == project.active_script_revision_id,
            ProductionScriptRevision.workspace_id == workspace_id,
        )
        .first()
    )
    if not rev or not (rev.beats_json or []):
        raise ValueError("Active script revision has no beats")

    assert_can_enqueue_job(db, workspace_id)
    existing = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.workspace_id == workspace_id,
            IngestionJob.job_type == "generate_voice",
            IngestionJob.input_ref == project_id,
            IngestionJob.status.in_(("pending", "retrying", "running")),
        )
        .first()
    )
    if existing:
        return existing

    job = IngestionJob(
        id=new_id(),
        job_type="generate_voice",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref=project_id,
        provider="elevenlabs",
        progress={"stage": "queued", "project_id": project_id},
    )
    project.voice_status = VOICE_STATUS_GENERATING
    project.status = PROJECT_STATUS_VOICING
    project.current_stage = "8c"
    project.error = None
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def get_latest_voice_run(
    db: Session, workspace_id: str, project_id: str
) -> ProductionVoiceRun | None:
    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        return None
    if project.active_voice_run_id:
        active = (
            db.query(ProductionVoiceRun)
            .filter(
                ProductionVoiceRun.id == project.active_voice_run_id,
                ProductionVoiceRun.workspace_id == workspace_id,
            )
            .first()
        )
        if active:
            return active
    return (
        db.query(ProductionVoiceRun)
        .filter(
            ProductionVoiceRun.project_id == project_id,
            ProductionVoiceRun.workspace_id == workspace_id,
        )
        .order_by(ProductionVoiceRun.created_at.desc())
        .first()
    )


def list_audio_assets(
    db: Session, workspace_id: str, voice_run_id: str
) -> list[ProductionAudioAsset]:
    return (
        db.query(ProductionAudioAsset)
        .filter(
            ProductionAudioAsset.voice_run_id == voice_run_id,
            ProductionAudioAsset.workspace_id == workspace_id,
        )
        .order_by(ProductionAudioAsset.sort_order.asc())
        .all()
    )


def get_audio_asset(
    db: Session, workspace_id: str, project_id: str, asset_id: str
) -> ProductionAudioAsset | None:
    return (
        db.query(ProductionAudioAsset)
        .filter(
            ProductionAudioAsset.id == asset_id,
            ProductionAudioAsset.project_id == project_id,
            ProductionAudioAsset.workspace_id == workspace_id,
        )
        .first()
    )


def resolve_audio_path(asset: ProductionAudioAsset) -> Path:
    root = _storage_root()
    path = Path(asset.file_path)
    if path.is_absolute():
        return path
    return root / path


def approve_voice_run(db: Session, workspace_id: str, project_id: str) -> ProductionProject:
    project = (
        db.query(ProductionProject)
        .filter(ProductionProject.id == project_id, ProductionProject.workspace_id == workspace_id)
        .first()
    )
    if not project:
        raise ValueError("Project not found")
    if project.voice_status not in {VOICE_STATUS_READY, VOICE_STATUS_APPROVED}:
        raise ValueError("Voice must be ready before approval")

    run = get_latest_voice_run(db, workspace_id, project_id)
    if not run or not (run.timeline_json or []):
        raise ValueError("No voice run ready to approve")

    older = (
        db.query(ProductionVoiceRun)
        .filter(
            ProductionVoiceRun.project_id == project_id,
            ProductionVoiceRun.status == VOICE_RUN_APPROVED,
            ProductionVoiceRun.id != run.id,
        )
        .all()
    )
    for o in older:
        o.status = VOICE_RUN_SUPERSEDED

    run.status = VOICE_RUN_APPROVED
    project.active_voice_run_id = run.id
    project.voice_status = VOICE_STATUS_APPROVED
    project.status = PROJECT_STATUS_VOICE_APPROVED
    project.current_stage = "8c"
    db.commit()
    db.refresh(project)
    return project


def run_generate_voice_job(db: Session, job: IngestionJob) -> None:
    settings = get_settings()
    project_id = job.input_ref
    if not project_id:
        job.status = "failed"
        job.error = "generate_voice missing project id"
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
    project.status = PROJECT_STATUS_VOICING
    project.voice_status = VOICE_STATUS_GENERATING
    project.current_stage = "8c"
    project.error = None
    progress: dict[str, Any] = {"stage": "tts", "project_id": project_id, "beat": 0}
    job.progress = progress
    db.commit()

    client = ElevenLabsClient(settings=settings)
    voice_id = settings.elevenlabs_voice_id.strip()
    model = (settings.elevenlabs_model or "eleven_multilingual_v2").strip()

    try:
        rev = (
            db.query(ProductionScriptRevision)
            .filter(ProductionScriptRevision.id == project.active_script_revision_id)
            .first()
        )
        if not rev:
            raise RuntimeError("Active script revision missing")

        beats = [b for b in (rev.beats_json or []) if isinstance(b, dict) and (b.get("narration") or "").strip()]
        if not beats:
            raise RuntimeError("No narratable beats")

        run = ProductionVoiceRun(
            id=new_id(),
            workspace_id=project.workspace_id,
            project_id=project.id,
            script_revision_id=rev.id,
            status=VOICE_RUN_DRAFT,
            voice_id=voice_id,
            model=model,
            timeline_json=[],
            total_duration_ms=0,
            settings_json={"stability_note": "platform_single_voice"},
        )
        db.add(run)
        db.flush()

        root = _storage_root()
        rel_dir = Path(project.workspace_id) / project.id / run.id
        abs_dir = root / rel_dir
        abs_dir.mkdir(parents=True, exist_ok=True)

        prev_ids: list[str] = []
        timeline: list[dict[str, Any]] = []
        cursor_ms = 0

        for i, beat in enumerate(beats):
            beat_id = str(beat.get("id") or f"b{i + 1}")
            narration = str(beat.get("narration") or "").strip()
            progress = {"stage": "tts", "project_id": project_id, "beat": i + 1, "total": len(beats)}
            job.progress = progress
            db.commit()

            audio, request_id = client.synthesize(
                text=narration,
                voice_id=voice_id,
                model_id=model,
                previous_request_ids=prev_ids or None,
            )
            if request_id:
                prev_ids.append(request_id)

            filename = f"{i:03d}_{beat_id}.mp3"
            abs_path = abs_dir / filename
            abs_path.write_bytes(audio)

            try:
                fallback_s = int(beat.get("approx_seconds") or 0)
            except (TypeError, ValueError):
                fallback_s = 0
            duration_ms = estimate_duration_ms(narration, fallback_seconds=fallback_s)

            asset = ProductionAudioAsset(
                id=new_id(),
                workspace_id=project.workspace_id,
                project_id=project.id,
                voice_run_id=run.id,
                beat_id=beat_id,
                sort_order=i,
                file_path=str(rel_dir / filename),
                content_type="audio/mpeg",
                byte_size=len(audio),
                duration_ms=duration_ms,
                elevenlabs_request_id=request_id,
                narration_snapshot=narration[:4000],
            )
            db.add(asset)
            db.flush()

            timeline.append(
                {
                    "beat_id": beat_id,
                    "asset_id": asset.id,
                    "sort_order": i,
                    "start_ms": cursor_ms,
                    "duration_ms": duration_ms,
                    "chapter_title": beat.get("chapter_title"),
                    "beat_role": beat.get("beat_role"),
                }
            )
            cursor_ms += duration_ms

        run.timeline_json = timeline
        run.total_duration_ms = cursor_ms
        project.voice_status = VOICE_STATUS_READY
        project.status = PROJECT_STATUS_VOICE_READY
        project.error = None
        progress = {"stage": "done", "project_id": project_id, "assets": len(timeline)}
        job.progress = progress
        job.item_count = len(timeline)
        job.status = "completed"
        job.error = None
        job.finished_at = now_utc()
        db.commit()
    except Exception as exc:
        log.exception("generate_voice_failed", project_id=project_id)
        project.voice_status = VOICE_STATUS_FAILED
        if project.status == PROJECT_STATUS_VOICING:
            project.status = PROJECT_STATUS_SCRIPT_APPROVED
        project.error = str(exc)[:2000]
        job.status = "failed"
        job.error = str(exc)[:2000]
        job.finished_at = now_utc()
        job.progress = {**progress, "stage": "failed"}
        db.commit()
    finally:
        client.close()
