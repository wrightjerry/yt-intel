"""Integration: discovery API workspace isolation + run enqueue."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.main import app
from app.models import DiscoveryCandidate, IngestionJob, Workspace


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


@pytest.mark.integration
def test_discovery_workspace_isolation(db):
    wa = Workspace(id=str(uuid4()), name="Disc A")
    wb = Workspace(id=str(uuid4()), name="Disc B")
    db.add_all([wa, wb])
    db.flush()

    now = datetime.now(timezone.utc)
    ca = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=wa.id,
        canonical_key="only-a",
        source_kind="dataforseo",
        title="Only in A",
        content_type="timely",
        evidence_json=[],
        metadata_json={},
        discovered_at=now,
        relevance_score=80,
        status="active",
    )
    cb = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=wb.id,
        canonical_key="only-b",
        source_kind="external_youtube",
        title="Only in B",
        content_type="hybrid",
        evidence_json=[],
        metadata_json={},
        discovered_at=now,
        relevance_score=70,
        status="active",
    )
    db.add_all([ca, cb])
    db.commit()

    try:
        with _client(db, wa.id) as client:
            r = client.get("/api/discovery/candidates")
            assert r.status_code == 200
            titles = [i["title"] for i in r.json()["items"]]
            assert "Only in A" in titles
            assert "Only in B" not in titles

            r = client.get(f"/api/discovery/candidates/{cb.id}")
            assert r.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(DiscoveryCandidate).filter(
            DiscoveryCandidate.workspace_id.in_([wa.id, wb.id])
        ).delete(synchronize_session=False)
        db.delete(wa)
        db.delete(wb)
        db.commit()


@pytest.mark.integration
def test_discovery_status_and_idempotent_upsert_path(db):
    w = Workspace(id=str(uuid4()), name="Disc Upsert")
    db.add(w)
    db.flush()
    now = datetime.now(timezone.utc)
    key = "same-key-rerun"
    c1 = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key=key,
        source_kind="dataforseo",
        title="Story v1",
        content_type="timely",
        evidence_json=[],
        metadata_json={},
        discovered_at=now,
        relevance_score=60,
        status="active",
    )
    db.add(c1)
    db.commit()

    try:
        with _client(db, w.id) as client:
            r = client.get("/api/discovery/status")
            assert r.status_code == 200
            body = r.json()
            assert "providers" in body
            assert "dataforseo" in body["providers"]

            from app.discovery.pipeline import upsert_discovery_candidates

            n = upsert_discovery_candidates(
                db,
                w.id,
                [
                    {
                        "canonical_key": key,
                        "source_kind": "mixed",
                        "title": "Story v2",
                        "topic": "story",
                        "angle": "Story v2",
                        "summary": None,
                        "why_now": "rerun",
                        "economic_mechanism": None,
                        "content_type": "hybrid",
                        "evidence_json": [{"url": "https://example.com/x"}],
                        "published_at": None,
                        "relevance_score": 90,
                        "novelty_score": 50,
                        "embedding": None,
                        "metadata_json": {"source_count": 2},
                        "trend_json": None,
                    }
                ],
            )
            db.commit()
            assert n == 1
            rows = (
                db.query(DiscoveryCandidate)
                .filter(DiscoveryCandidate.workspace_id == w.id, DiscoveryCandidate.canonical_key == key)
                .all()
            )
            assert len(rows) == 1
            assert rows[0].title == "Story v2"
            assert rows[0].source_kind == "mixed"

            r = client.post(f"/api/discovery/candidates/{rows[0].id}/reject")
            assert r.status_code == 200
            assert r.json()["status"] == "rejected"
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(IngestionJob).filter(IngestionJob.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.query(DiscoveryCandidate).filter(DiscoveryCandidate.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.delete(w)
        db.commit()


@pytest.mark.integration
def test_discovery_run_stores_include_dataforseo_flag(db):
    from app.models import ApiRawResponse, ApiUsage

    w = Workspace(id=str(uuid4()), name="Disc Toggle")
    db.add(w)
    db.commit()
    try:
        with _client(db, w.id) as client:
            r = client.post("/api/discovery/run", json={})
            assert r.status_code == 200
            job = r.json()["job"]
            assert job["job_type"] == "run_discovery"
            progress = job.get("progress") or {}
            assert progress.get("include_dataforseo") is False

            # Cancel before worker races; keep progress assertion from enqueue payload
            pending = db.query(IngestionJob).filter(IngestionJob.id == job["id"]).one()
            pending.status = "cancelled"
            db.commit()

            r2 = client.post("/api/discovery/run", json={"include_dataforseo": True})
            assert r2.status_code == 200
            progress2 = r2.json()["job"].get("progress") or {}
            assert progress2.get("include_dataforseo") is True
            assert "dataforseo" in r2.json()["note"].lower()

            # Cancel second job too so worker does not keep it
            j2 = db.query(IngestionJob).filter(IngestionJob.id == r2.json()["job"]["id"]).one()
            j2.status = "cancelled"
            db.commit()
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        job_ids = [
            jid
            for (jid,) in db.query(IngestionJob.id)
            .filter(IngestionJob.workspace_id == w.id)
            .all()
        ]
        if job_ids:
            db.query(ApiUsage).filter(ApiUsage.ingestion_job_id.in_(job_ids)).delete(
                synchronize_session=False
            )
            db.query(ApiRawResponse).filter(ApiRawResponse.ingestion_job_id.in_(job_ids)).delete(
                synchronize_session=False
            )
        db.query(DiscoveryCandidate).filter(DiscoveryCandidate.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.query(IngestionJob).filter(IngestionJob.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.delete(w)
        db.commit()


@pytest.mark.integration
def test_discovery_filters_content_type(db):
    w = Workspace(id=str(uuid4()), name="Disc Filter")
    db.add(w)
    db.flush()
    now = datetime.now(timezone.utc)
    db.add_all(
        [
            DiscoveryCandidate(
                id=str(uuid4()),
                workspace_id=w.id,
                canonical_key="t1",
                source_kind="dataforseo",
                title="Timely one",
                content_type="timely",
                evidence_json=[],
                metadata_json={},
                discovered_at=now,
                status="active",
            ),
            DiscoveryCandidate(
                id=str(uuid4()),
                workspace_id=w.id,
                canonical_key="e1",
                source_kind="external_youtube",
                title="Evergreen one",
                content_type="evergreen",
                evidence_json=[],
                metadata_json={},
                discovered_at=now,
                status="active",
            ),
        ]
    )
    db.commit()
    try:
        with _client(db, w.id) as client:
            r = client.get("/api/discovery/candidates?content_type=evergreen")
            assert r.status_code == 200
            titles = [i["title"] for i in r.json()["items"]]
            assert titles == ["Evergreen one"]
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(DiscoveryCandidate).filter(DiscoveryCandidate.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.delete(w)
        db.commit()
