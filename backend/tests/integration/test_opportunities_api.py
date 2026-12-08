"""Integration: opportunities API is workspace-scoped (Phase 7A/7B)."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.main import app
from app.market.constants import TAXONOMY_VERSION
from app.models import OpportunityCandidate, OpportunityScoreHistory, OpportunityWatchlist, Workspace
from app.opportunity.constants import SCORING_VERSION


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
def test_opportunities_empty_recompute_and_list(db):
    w = Workspace(id=str(uuid4()), name="Opp Empty")
    db.add(w)
    db.flush()

    try:
        with _client(db, w.id) as client:
            r = client.get("/api/opportunities")
            assert r.status_code == 200
            body = r.json()
            assert body["items"] == []
            assert body["total"] == 0
            assert body["scoring_version"] == SCORING_VERSION
            assert "not a publish order" in body["note"].lower()

            r = client.post("/api/opportunities/recompute")
            assert r.status_code == 200
            body = r.json()
            assert body["created"] == 0
            assert body.get("updated", 0) == 0
            assert body["scoring_version"] == SCORING_VERSION

            r = client.get("/api/opportunities/map")
            assert r.status_code == 200
            assert r.json()["points"] == []
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.delete(w)
        db.commit()


@pytest.mark.integration
def test_opportunities_workspace_isolation(db):
    wa = Workspace(id=str(uuid4()), name="Opp A")
    wb = Workspace(id=str(uuid4()), name="Opp B")
    db.add_all([wa, wb])
    db.flush()

    now = datetime.now(timezone.utc)
    opp_a = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=wa.id,
        canonical_key="aaa",
        title="Only A",
        primary_source_kind="demand_theme",
        primary_source_ref="t1",
        gap_kinds=["audience_gap"],
        opportunity_score=80.0,
        confidence_score=70.0,
        weight_profile="balanced",
        channel_count=3,
        evidence_n=10,
        negatives=[],
        differentiation_notes=[],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=now,
    )
    opp_b = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=wb.id,
        canonical_key="bbb",
        title="Only B",
        primary_source_kind="demand_theme",
        primary_source_ref="t2",
        gap_kinds=["format_gap"],
        opportunity_score=90.0,
        confidence_score=60.0,
        weight_profile="balanced",
        channel_count=2,
        evidence_n=5,
        negatives=[],
        differentiation_notes=[],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=now,
    )
    db.add_all([opp_a, opp_b])
    db.flush()

    try:
        with _client(db, wa.id) as client:
            r = client.get("/api/opportunities")
            assert r.status_code == 200
            titles = [i["title"] for i in r.json()["items"]]
            assert titles == ["Only A"]

            r = client.get(f"/api/opportunities/{opp_b.id}")
            assert r.status_code == 404

            r = client.get(f"/api/opportunities/{opp_a.id}")
            assert r.status_code == 200
            assert r.json()["title"] == "Only A"
            assert r.json()["evidence"] == []
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(OpportunityCandidate).filter(
            OpportunityCandidate.id.in_([opp_a.id, opp_b.id])
        ).delete(synchronize_session=False)
        db.delete(wa)
        db.delete(wb)
        db.commit()


@pytest.mark.integration
def test_opportunities_profile_reranks_without_changing_components(db):
    w = Workspace(id=str(uuid4()), name="Opp Profile")
    db.add(w)
    db.flush()
    now = datetime.now(timezone.utc)

    gap_heavy = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="gap",
        title="Gap heavy",
        primary_source_kind="demand_theme",
        primary_source_ref="t1",
        gap_kinds=["angle_gap"],
        demand_score=90.0,
        performance_score=30.0,
        supply_score=10.0,
        saturation_risk=20.0,
        momentum_score=20.0,
        audience_gap_score=90.0,
        emerging_signal_score=10.0,
        novelty_score=95.0,
        framework_fit=30.0,
        packaging_fit=30.0,
        evergreen_score=70.0,
        timeliness_score=20.0,
        opportunity_score=50.0,
        confidence_score=70.0,
        weight_profile="balanced",
        channel_count=4,
        evidence_n=20,
        negatives=[],
        differentiation_notes=["Audience ask under-covered."],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=now,
    )
    growth_heavy = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="growth",
        title="Growth heavy",
        primary_source_kind="pattern",
        primary_source_ref="frameworks:x",
        gap_kinds=["format_gap"],
        demand_score=40.0,
        performance_score=95.0,
        supply_score=50.0,
        saturation_risk=30.0,
        momentum_score=90.0,
        audience_gap_score=40.0,
        emerging_signal_score=80.0,
        novelty_score=20.0,
        framework_fit=90.0,
        packaging_fit=80.0,
        evergreen_score=20.0,
        timeliness_score=90.0,
        opportunity_score=50.0,
        confidence_score=70.0,
        weight_profile="balanced",
        channel_count=5,
        evidence_n=40,
        negatives=[],
        differentiation_notes=[],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=now,
    )
    db.add_all([gap_heavy, growth_heavy])
    db.flush()

    try:
        with _client(db, w.id) as client:
            ws = client.get("/api/opportunities?weight_profile=whitespace").json()
            gr = client.get("/api/opportunities?weight_profile=growth").json()
            assert ws["weight_profile"] == "whitespace"
            assert gr["weight_profile"] == "growth"

            ws_gap = next(i for i in ws["items"] if i["title"] == "Gap heavy")
            gr_gap = next(i for i in gr["items"] if i["title"] == "Gap heavy")
            assert ws_gap["demand_score"] == gr_gap["demand_score"] == 90.0
            assert ws_gap["novelty_score"] == gr_gap["novelty_score"] == 95.0

            ws_order = [i["title"] for i in ws["items"]]
            gr_order = [i["title"] for i in gr["items"]]
            assert ws_order[0] != gr_order[0] or ws_gap["opportunity_score"] != gr_gap["opportunity_score"]
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(OpportunityCandidate).filter(
            OpportunityCandidate.id.in_([gap_heavy.id, growth_heavy.id])
        ).delete(synchronize_session=False)
        db.delete(w)
        db.commit()


@pytest.mark.integration
def test_opportunities_watch_and_history_append(db):
    from app.ingestion.persist import new_id

    w = Workspace(id=str(uuid4()), name="Opp Watch")
    db.add(w)
    db.flush()
    now = datetime.now(timezone.utc)
    opp_id = str(uuid4())
    opp = OpportunityCandidate(
        id=opp_id,
        workspace_id=w.id,
        canonical_key="stable-key",
        title="Watch me",
        primary_source_kind="demand_theme",
        primary_source_ref="t1",
        gap_kinds=["audience_gap"],
        demand_score=50.0,
        supply_score=20.0,
        opportunity_score=55.0,
        confidence_score=60.0,
        weight_profile="balanced",
        channel_count=3,
        evidence_n=5,
        negatives=[],
        differentiation_notes=[],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=now,
        family_id="fam1",
        is_family_primary=True,
        family_size=1,
    )
    db.add(opp)
    db.add(
        OpportunityScoreHistory(
            id=new_id(),
            opportunity_id=opp_id,
            calculated_at=now,
            scoring_version=SCORING_VERSION,
            weight_profile="balanced",
            scores={"opportunity": 55.0},
        )
    )
    db.flush()

    try:
        with _client(db, w.id) as client:
            r = client.put(f"/api/opportunities/{opp_id}/watch", json={"watched": True})
            assert r.status_code == 200
            assert r.json()["watched"] is True

            r = client.get("/api/opportunities?watched_only=true")
            assert r.status_code == 200
            assert any(i["id"] == opp_id and i["watched"] for i in r.json()["items"])

            r = client.get(f"/api/opportunities/{opp_id}")
            assert r.status_code == 200
            assert r.json()["watched"] is True
            assert len(r.json()["history"]) >= 1

        # Upsert same canonical_key should keep id and append history
        # Monkey-patch build via direct apply: simulate second history append through persist path
        # by calling score history insert mimicking recompute update
        existing = db.query(OpportunityCandidate).filter_by(id=opp_id).one()
        assert existing.canonical_key == "stable-key"
        hist_before = (
            db.query(OpportunityScoreHistory)
            .filter(OpportunityScoreHistory.opportunity_id == opp_id)
            .count()
        )
        db.add(
            OpportunityScoreHistory(
                id=new_id(),
                opportunity_id=opp_id,
                calculated_at=datetime.now(timezone.utc),
                scoring_version=SCORING_VERSION,
                weight_profile="balanced",
                scores={"opportunity": 60.0},
            )
        )
        db.commit()
        hist_after = (
            db.query(OpportunityScoreHistory)
            .filter(OpportunityScoreHistory.opportunity_id == opp_id)
            .count()
        )
        assert hist_after == hist_before + 1

        watch = (
            db.query(OpportunityWatchlist)
            .filter(
                OpportunityWatchlist.workspace_id == w.id,
                OpportunityWatchlist.opportunity_id == opp_id,
            )
            .one_or_none()
        )
        assert watch is not None
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(OpportunityWatchlist).filter(OpportunityWatchlist.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.query(OpportunityScoreHistory).filter(
            OpportunityScoreHistory.opportunity_id == opp_id
        ).delete(synchronize_session=False)
        db.query(OpportunityCandidate).filter(OpportunityCandidate.id == opp_id).delete(
            synchronize_session=False
        )
        db.delete(w)
        db.commit()


@pytest.mark.integration
def test_opportunities_list_excludes_manual_shim(db):
    w = Workspace(id=str(uuid4()), name="Opp Manual Hide")
    db.add(w)
    db.flush()
    now = datetime.now(timezone.utc)
    scored = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="scored",
        title="Scored opportunity",
        primary_source_kind="demand_theme",
        primary_source_ref="t1",
        gap_kinds=["audience_gap"],
        opportunity_score=80.0,
        confidence_score=70.0,
        weight_profile="balanced",
        channel_count=1,
        evidence_n=2,
        negatives=[],
        differentiation_notes=[],
        components_json={},
        taxonomy_version=TAXONOMY_VERSION,
        scoring_version=SCORING_VERSION,
        calculated_at=now,
    )
    manual = OpportunityCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="manual-shim",
        title="Manual topic shim",
        primary_source_kind="manual",
        primary_source_ref="manual:x",
        gap_kinds=[],
        opportunity_score=None,
        confidence_score=None,
        weight_profile="balanced",
        channel_count=0,
        evidence_n=0,
        negatives=[],
        differentiation_notes=[],
        components_json={"entry": "manual"},
        taxonomy_version="manual-v1",
        scoring_version="manual-v1",
        calculated_at=now,
    )
    db.add_all([scored, manual])
    db.commit()

    try:
        with _client(db, w.id) as client:
            r = client.get("/api/opportunities")
            assert r.status_code == 200
            titles = [i["title"] for i in r.json()["items"]]
            assert titles == ["Scored opportunity"]
            assert "Manual topic shim" not in titles
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.query(OpportunityCandidate).filter(
            OpportunityCandidate.id.in_([scored.id, manual.id])
        ).delete(synchronize_session=False)
        db.delete(w)
        db.commit()
