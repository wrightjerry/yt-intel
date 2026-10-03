"""Integration: Phase 8C voice generate / approve gates."""

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.ingestion.persist import new_id, now_utc
from app.main import app
from app.market.constants import TAXONOMY_VERSION
from app.models import (
    IngestionJob,
    OpportunityCandidate,
    ProductionAudioAsset,
    ProductionProject,
    ProductionScriptRevision,
    ProductionVoiceRun,
    Workspace,
)
from app.opportunity.constants import SCORING_VERSION
from app.production.constants import (
    PROJECT_STATUS_SCRIPT_APPROVED,
    PROJECT_STATUS_VOICE_APPROVED,
    PROJECT_STATUS_VOICE_READY,
    PROJECT_STATUS_VOICING,
    RESEARCH_COMPLETED,
    REVISION_APPROVED,
    SCRIPT_STATUS_APPROVED,
    VOICE_STATUS_GENERATING,
    VOICE_STATUS_READY,
)
from app.production.voice import enqueue_voice_generation, run_generate_voice_job


@pytest.fixture()
def db():
    from app.db.session import get_session_factory

    Session = get_session_factory()
    session = Session()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


def _client(db, workspace_id: str):
    def override_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_workspace_context] = lambda: WorkspaceContext(
        user_id="u", workspace_id=workspace_id
    )
    return TestClient(app)


def _seed_script_approved(db, workspace_id: str) -> ProductionProject:
    opp = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=workspace_id,
        canonical_key=str(uuid4())[:32],
        title="Bubbles",
        primary_source_kind="demand_theme",
        primary_source_ref="t1",
        gap_kinds=[],
        opportunity_score=80.0,
        confidence_score=70.0,
        weight_profile="balanced",
        channel_count=1,
        evidence_n=1,
        negatives=[],
        differentiation_notes=[],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=datetime.now(timezone.utc),
    )
    db.add(opp)
    db.flush()
    project = ProductionProject(
        id=new_id(),
        workspace_id=workspace_id,
        opportunity_candidate_id=opp.id,
        title_snapshot="Bubbles",
        status=PROJECT_STATUS_SCRIPT_APPROVED,
        current_stage="8b",
        research_status=RESEARCH_COMPLETED,
        script_status=SCRIPT_STATUS_APPROVED,
        voice_status="pending",
        creative_brief_json={"central_question": "Why bubbles?"},
        story_architecture_json={"chapters": []},
        prompt_versions_json={},
        metadata_json={},
    )
    db.add(project)
    db.flush()
    rev = ProductionScriptRevision(
        id=new_id(),
        workspace_id=workspace_id,
        project_id=project.id,
        revision_number=1,
        status=REVISION_APPROVED,
        beats_json=[
            {
                "id": "b1",
                "narration": "Tulip mania was an early financial bubble.",
                "approx_seconds": 8,
                "beat_role": "hook",
                "chapter_title": "Hook",
            },
            {
                "id": "b2",
                "narration": "Then crypto repeated the pattern.",
                "approx_seconds": 6,
                "beat_role": "evidence",
            },
        ],
        title_options_json=[{"title": "T1", "rationale": "a"}],
        thumbnail_concepts_json=[{"concept": "C1"}],
        selected_title_index=0,
        selected_thumb_index=0,
        approx_duration_seconds=14,
        word_count=12,
        prompt_versions_json={},
    )
    db.add(rev)
    project.active_script_revision_id = rev.id
    db.commit()
    return project


def _cleanup(db, *workspace_ids: str):
    try:
        db.rollback()
    except Exception:
        pass
    db.query(ProductionAudioAsset).filter(
        ProductionAudioAsset.workspace_id.in_(workspace_ids)
    ).delete(synchronize_session=False)
    db.query(ProductionVoiceRun).filter(
        ProductionVoiceRun.workspace_id.in_(workspace_ids)
    ).delete(synchronize_session=False)
    db.query(ProductionScriptRevision).filter(
        ProductionScriptRevision.workspace_id.in_(workspace_ids)
    ).delete(synchronize_session=False)
    db.query(ProductionProject).filter(ProductionProject.workspace_id.in_(workspace_ids)).delete(
        synchronize_session=False
    )
    db.query(IngestionJob).filter(IngestionJob.workspace_id.in_(workspace_ids)).delete(
        synchronize_session=False
    )
    db.query(OpportunityCandidate).filter(
        OpportunityCandidate.workspace_id.in_(workspace_ids)
    ).delete(synchronize_session=False)
    for wid in workspace_ids:
        w = db.get(Workspace, wid)
        if w:
            db.delete(w)
    try:
        db.commit()
    except Exception:
        db.rollback()


@pytest.mark.integration
def test_generate_voice_requires_keys(db, monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "")
    monkeypatch.setenv("PRODUCTION_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr("app.main.start_worker", lambda: None)
    monkeypatch.setattr("app.main.stop_worker", lambda: None)
    from app.config import get_settings

    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Voice Gate")
    db.add(w)
    db.flush()
    project = _seed_script_approved(db, w.id)

    try:
        with _client(db, w.id) as client:
            r = client.post(f"/api/production/projects/{project.id}/voice")
            assert r.status_code == 400
            assert "ELEVENLABS_API_KEY" in r.text
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, w.id)


@pytest.mark.integration
def test_enqueue_voice_requires_script_approved(db, monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice-abc")
    monkeypatch.setenv("PRODUCTION_STORAGE_DIR", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Voice Status Gate")
    db.add(w)
    db.flush()
    project = _seed_script_approved(db, w.id)
    project.status = "research_ready"
    db.commit()

    try:
        with pytest.raises(ValueError, match="script_approved"):
            enqueue_voice_generation(db, w.id, project.id)
    finally:
        get_settings.cache_clear()
        _cleanup(db, w.id)


@pytest.mark.integration
def test_generate_voice_job_and_approve(db, monkeypatch, tmp_path):
    """Run TTS job synchronously (status=running) so a live uvicorn worker cannot claim it."""
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice-abc")
    monkeypatch.setenv("PRODUCTION_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr("app.main.start_worker", lambda: None)
    monkeypatch.setattr("app.main.stop_worker", lambda: None)
    from app.config import get_settings

    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Voice Gen")
    db.add(w)
    db.flush()
    project = _seed_script_approved(db, w.id)

    class FakeElevenLabs:
        def __init__(self, *args, **kwargs):
            self.n = 0

        def synthesize(self, *, text, voice_id, model_id, previous_request_ids=None):
            self.n += 1
            return b"FAKEMP3" + bytes([self.n]), f"req-{self.n}"

        def close(self):
            pass

    job = IngestionJob(
        id=new_id(),
        job_type="generate_voice",
        status="running",
        workspace_id=w.id,
        channel_id=None,
        input_ref=project.id,
        provider="elevenlabs",
        progress={"stage": "test"},
        started_at=now_utc(),
    )
    project.status = PROJECT_STATUS_VOICING
    project.voice_status = VOICE_STATUS_GENERATING
    project.current_stage = "8c"
    db.add(job)
    db.commit()

    try:
        with patch("app.production.voice.ElevenLabsClient", FakeElevenLabs):
            run_generate_voice_job(db, job)

        db.refresh(job)
        assert job.status == "completed", job.error
        db.refresh(project)
        assert project.status == PROJECT_STATUS_VOICE_READY
        assert project.voice_status == VOICE_STATUS_READY

        run = (
            db.query(ProductionVoiceRun)
            .filter(ProductionVoiceRun.project_id == project.id)
            .first()
        )
        assert run is not None
        assert len(run.timeline_json) == 2
        assets = (
            db.query(ProductionAudioAsset)
            .filter(ProductionAudioAsset.voice_run_id == run.id)
            .order_by(ProductionAudioAsset.sort_order.asc())
            .all()
        )
        assert len(assets) == 2
        for a in assets:
            path = Path(tmp_path) / a.file_path
            assert path.is_file()
            assert path.read_bytes().startswith(b"FAKEMP3")

        with _client(db, w.id) as client:
            r = client.get(f"/api/production/projects/{project.id}/voice")
            assert r.status_code == 200
            body = r.json()
            assert body["status"] == "draft"
            assert len(body["assets"]) == 2

            audio_id = body["assets"][0]["id"]
            r = client.get(f"/api/production/projects/{project.id}/voice/audio/{audio_id}")
            assert r.status_code == 200
            assert r.content.startswith(b"FAKEMP3")

            r = client.post(f"/api/production/projects/{project.id}/voice/approve")
            assert r.status_code == 200
            assert r.json()["status"] == PROJECT_STATUS_VOICE_APPROVED
            assert r.json()["voice_status"] == "approved"
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, w.id)
