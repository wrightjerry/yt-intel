"""Integration: Phase 8B script generate / approve gates."""

from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.ingestion.persist import new_id
from app.main import app
from app.market.constants import TAXONOMY_VERSION
from app.models import (
    IngestionJob,
    OpportunityCandidate,
    ProductionClaim,
    ProductionProject,
    ProductionScriptRevision,
    Workspace,
)
from app.opportunity.constants import SCORING_VERSION
from app.production.constants import (
    PROJECT_STATUS_APPROVED_SCRIPT,
    PROJECT_STATUS_SCRIPT_APPROVED,
    PROJECT_STATUS_SCRIPT_READY,
    RESEARCH_COMPLETED,
    SCRIPT_STATUS_READY,
)
from app.production.script import run_generate_script_job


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


def _seed_approved_project(db, workspace_id: str) -> ProductionProject:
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
        status=PROJECT_STATUS_APPROVED_SCRIPT,
        current_stage="8a",
        research_status=RESEARCH_COMPLETED,
        script_status="pending",
        creative_brief_json={"central_question": "Why bubbles?"},
        story_architecture_json={
            "chapters": [{"id": "c1", "title": "Hook", "purpose": "open", "beats": ["a"]}]
        },
        prompt_versions_json={},
        metadata_json={},
    )
    db.add(project)
    db.flush()
    claim = ProductionClaim(
        id=new_id(),
        workspace_id=workspace_id,
        project_id=project.id,
        claim_text="Tulip mania was an early financial bubble.",
        claim_type="fact",
        status="verified",
        confidence=90,
        script_usable=True,
        evidence_json=[{"source_id": "x"}],
        contradicting_json=[],
        sort_order=0,
    )
    db.add(claim)
    db.commit()
    return project


def _cleanup(db, *workspace_ids: str):
    db.query(ProductionScriptRevision).filter(
        ProductionScriptRevision.workspace_id.in_(workspace_ids)
    ).delete(synchronize_session=False)
    db.query(ProductionClaim).filter(ProductionClaim.workspace_id.in_(workspace_ids)).delete(
        synchronize_session=False
    )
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
    db.commit()


@pytest.mark.integration
def test_generate_script_requires_approved_status(db, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    from app.config import get_settings

    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Script Gate")
    db.add(w)
    db.flush()
    project = _seed_approved_project(db, w.id)
    project.status = "research_ready"
    db.commit()

    try:
        with _client(db, w.id) as client:
            r = client.post(f"/api/production/projects/{project.id}/script")
            assert r.status_code == 400
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, w.id)


@pytest.mark.integration
def test_generate_script_job_and_approve(db, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    from app.config import get_settings

    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Script Gen")
    db.add(w)
    db.flush()
    project = _seed_approved_project(db, w.id)
    claim = (
        db.query(ProductionClaim)
        .filter(ProductionClaim.project_id == project.id)
        .first()
    )
    assert claim is not None

    def fake_complete(*, system: str, user: str, model: str):
        import json

        payload = {
            "beats": [
                {
                    "id": "b1",
                    "chapter_id": "c1",
                    "chapter_title": "Hook",
                    "narration": "Tulip mania was an early financial bubble.",
                    "approx_seconds": 20,
                    "claim_ids": [claim.id],
                    "beat_role": "evidence",
                },
                {
                    "id": "b2",
                    "narration": "Meanwhile the story turns.",
                    "approx_seconds": 10,
                    "claim_ids": [],
                    "beat_role": "transition",
                },
                {
                    "id": "b3",
                    "narration": "Tulip mania was an early financial bubble — again as payoff.",
                    "approx_seconds": 15,
                    "claim_ids": [claim.id],
                    "beat_role": "payoff",
                },
            ],
            "title_options": [
                {"title": "T1", "rationale": "a"},
                {"title": "T2", "rationale": "b"},
                {"title": "T3", "rationale": "c"},
            ],
            "thumbnail_concepts": [
                {"concept": "Split tulip crypto", "mood": "tense"},
                {"concept": "Chart crash", "text_overlay": "FOMO"},
            ],
        }
        return json.dumps(payload), {"input_tokens": 1, "output_tokens": 1}

    class FakeOpenAI:
        def complete_json(self, **kwargs):
            return fake_complete(**kwargs)

        def close(self):
            pass

    try:
        with _client(db, w.id) as client:
            r = client.post(f"/api/production/projects/{project.id}/script")
            assert r.status_code == 200, r.text

        job = (
            db.query(IngestionJob)
            .filter(
                IngestionJob.input_ref == project.id,
                IngestionJob.job_type == "generate_script",
            )
            .first()
        )
        assert job is not None

        with patch("app.production.script.OpenAIClient", return_value=FakeOpenAI()):
            run_generate_script_job(db, job)

        db.refresh(job)
        assert job.status == "completed", job.error
        db.refresh(project)
        assert project.status == PROJECT_STATUS_SCRIPT_READY
        assert project.script_status == SCRIPT_STATUS_READY

        rev = (
            db.query(ProductionScriptRevision)
            .filter(ProductionScriptRevision.project_id == project.id)
            .first()
        )
        assert rev is not None
        assert len(rev.beats_json) >= 3
        assert len(rev.title_options_json) >= 3

        with _client(db, w.id) as client:
            r = client.get(f"/api/production/projects/{project.id}/script")
            assert r.status_code == 200
            assert r.json()["revision_number"] == 1

            r = client.patch(
                f"/api/production/projects/{project.id}/script",
                json={"selected_title_index": 1},
            )
            assert r.status_code == 200
            assert r.json()["selected_title_index"] == 1

            r = client.post(f"/api/production/projects/{project.id}/script/approve")
            assert r.status_code == 200
            assert r.json()["status"] == PROJECT_STATUS_SCRIPT_APPROVED
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, w.id)
