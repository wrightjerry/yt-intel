"""Integration: Phase 8A production API workspace isolation + gates."""

from datetime import datetime, timezone
from uuid import uuid4
from unittest.mock import patch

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
    ProductionSource,
    Workspace,
)
from app.opportunity.constants import SCORING_VERSION
from app.production.constants import (
    PROJECT_STATUS_APPROVED_SCRIPT,
    PROJECT_STATUS_RESEARCH_READY,
    RESEARCH_COMPLETED,
)
from app.production.pipeline import run_research_job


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


def _opp(workspace_id: str, title: str = "Test Opp") -> OpportunityCandidate:
    return OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=workspace_id,
        canonical_key=str(uuid4())[:32],
        title=title,
        primary_source_kind="demand_theme",
        primary_source_ref="t1",
        gap_kinds=["audience_gap"],
        opportunity_score=80.0,
        confidence_score=70.0,
        weight_profile="balanced",
        channel_count=1,
        evidence_n=2,
        negatives=[],
        differentiation_notes=["Differentiate"],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=datetime.now(timezone.utc),
    )


def _cleanup(db, *workspace_ids: str):
    db.query(ProductionClaim).filter(ProductionClaim.workspace_id.in_(workspace_ids)).delete(
        synchronize_session=False
    )
    db.query(ProductionSource).filter(ProductionSource.workspace_id.in_(workspace_ids)).delete(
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
def test_production_workspace_isolation(db):
    wa = Workspace(id=str(uuid4()), name="Prod A")
    wb = Workspace(id=str(uuid4()), name="Prod B")
    db.add_all([wa, wb])
    db.flush()
    opp_a = _opp(wa.id, "Only A")
    opp_b = _opp(wb.id, "Only B")
    db.add_all([opp_a, opp_b])
    db.commit()

    try:
        with _client(db, wa.id) as client:
            r = client.post("/api/production/projects", json={"opportunity_id": opp_a.id})
            assert r.status_code == 200, r.text
            project_a = r.json()
            assert project_a["title_snapshot"] == "Only A"

            r = client.post("/api/production/projects", json={"opportunity_id": opp_b.id})
            assert r.status_code == 404

            r = client.get("/api/production/projects")
            assert r.status_code == 200
            assert r.json()["total"] == 1
            assert r.json()["items"][0]["id"] == project_a["id"]

        with _client(db, wb.id) as client:
            r = client.get(f"/api/production/projects/{project_a['id']}")
            assert r.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, wa.id, wb.id)


@pytest.mark.integration
def test_approve_script_blocked_until_research_completed(db):
    w = Workspace(id=str(uuid4()), name="Prod Approve")
    db.add(w)
    db.flush()
    opp = _opp(w.id)
    db.add(opp)
    db.commit()

    try:
        with _client(db, w.id) as client:
            r = client.post("/api/production/projects", json={"opportunity_id": opp.id})
            assert r.status_code == 200
            pid = r.json()["id"]

            r = client.post(f"/api/production/projects/{pid}/approve-script")
            assert r.status_code == 400
            assert "Research must be completed" in r.json()["detail"]

            project = db.get(ProductionProject, pid)
            assert project is not None
            project.research_status = RESEARCH_COMPLETED
            project.status = PROJECT_STATUS_RESEARCH_READY
            db.commit()

            r = client.post(f"/api/production/projects/{pid}/approve-script")
            assert r.status_code == 200
            assert r.json()["status"] == PROJECT_STATUS_APPROVED_SCRIPT
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, w.id)


@pytest.mark.integration
def test_research_enqueue_requires_openai_key(db, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Prod Key")
    db.add(w)
    db.flush()
    opp = _opp(w.id)
    db.add(opp)
    db.commit()

    try:
        with _client(db, w.id) as client:
            r = client.post("/api/production/projects", json={"opportunity_id": opp.id})
            assert r.status_code == 200
            pid = r.json()["id"]
            r = client.post(f"/api/production/projects/{pid}/research")
            assert r.status_code == 400
            assert "OPENAI_API_KEY" in r.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        get_settings.cache_clear()
        _cleanup(db, w.id)


@pytest.mark.integration
def test_research_job_persists_sources_claims_brief(db, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    from app.config import get_settings

    get_settings.cache_clear()

    w = Workspace(id=str(uuid4()), name="Prod Research")
    db.add(w)
    db.flush()
    opp = _opp(w.id, "Widget monopoly")
    db.add(opp)
    db.commit()

    def fake_claims(client, *, model, ctx, sources):
        sid = sources[0].id if sources else "x"
        return [
            {
                "claim_text": "Widgets grew.",
                "status": "verified",
                "script_usable": True,
                "claim_type": "fact",
                "confidence": 80,
                "evidence": [{"source_id": sid, "excerpt": "grew"}],
            }
        ]

    def fake_competitor(client, *, model, ctx):
        return {
            "already_explained": ["a"],
            "audience_asks": ["why"],
            "competitors_ignore": ["risk"],
            "research_gaps": [],
            "original_angle": "Risk angle",
        }

    def fake_brief(client, *, model, ctx, claims, competitor):
        return {
            "central_question": "Q?",
            "viewer_promise": "P",
            "core_thesis": "T",
            "original_angle": "Risk angle",
        }

    def fake_story(client, *, model, ctx, brief):
        return {
            "runtime_target_minutes": 14,
            "chapters": [
                {
                    "id": "c1",
                    "title": "Hook",
                    "purpose": "open",
                    "beats": ["b1"],
                    "approx_minutes": 2,
                }
            ],
        }

    class FakeOpenAI:
        def complete_json(self, **kwargs):
            raise AssertionError("should not call real OpenAI")

        def close(self):
            pass

    try:
        with _client(db, w.id) as client:
            r = client.post("/api/production/projects", json={"opportunity_id": opp.id})
            assert r.status_code == 200
            pid = r.json()["id"]

        job = IngestionJob(
            id=new_id(),
            job_type="research_project",
            status="pending",
            workspace_id=w.id,
            input_ref=pid,
            provider="production",
            progress={},
        )
        db.add(job)
        db.commit()

        with (
            patch("app.production.pipeline.OpenAIClient", return_value=FakeOpenAI()),
            patch("app.production.pipeline.dataforseo_configured", return_value=False),
            patch("app.production.pipeline._extract_claims", side_effect=fake_claims),
            patch("app.production.pipeline._competitor_gap", side_effect=fake_competitor),
            patch("app.production.pipeline._creative_brief", side_effect=fake_brief),
            patch("app.production.pipeline._story_architecture", side_effect=fake_story),
        ):
            run_research_job(db, job)

        db.refresh(job)
        assert job.status == "completed", job.error
        project = db.get(ProductionProject, pid)
        assert project is not None
        assert project.research_status == RESEARCH_COMPLETED
        assert project.status == PROJECT_STATUS_RESEARCH_READY
        assert project.creative_brief_json is not None
        assert project.story_architecture_json is not None
        sources = db.query(ProductionSource).filter(ProductionSource.project_id == pid).all()
        assert len(sources) >= 1
        claims = db.query(ProductionClaim).filter(ProductionClaim.project_id == pid).all()
        assert len(claims) == 1
        assert claims[0].script_usable is True
        assert project.metadata_json.get("thin_external_research") is True
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        get_settings.cache_clear()
        _cleanup(db, w.id)


@pytest.mark.integration
def test_create_project_from_topic(db):
    w = Workspace(id=str(uuid4()), name="Prod Manual Topic")
    db.add(w)
    db.commit()

    try:
        with _client(db, w.id) as client:
            r = client.post(
                "/api/production/projects/from-topic",
                json={
                    "title": "Why credit card debt feels endless",
                    "angle": "psychology of minimum payments",
                },
            )
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["title_snapshot"] == "Why credit card debt feels endless"
            assert body["metadata_json"]["entry"] == "manual"
            assert body["metadata_json"]["manual_angle"] == "psychology of minimum payments"

            opp = db.get(OpportunityCandidate, body["opportunity_candidate_id"])
            assert opp is not None
            assert opp.primary_source_kind == "manual"

            r = client.post(
                "/api/production/projects/from-topic",
                json={"title": "Short"},
            )
            assert r.status_code == 400
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        _cleanup(db, w.id)
