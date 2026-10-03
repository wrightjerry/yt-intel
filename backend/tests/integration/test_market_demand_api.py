"""Integration smoke: market demand is workspace-scoped."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.db.session import get_db
from app.main import app
from app.market.constants import TAXONOMY_VERSION
from app.models import Workspace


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


@pytest.mark.integration
def test_market_demand_empty_workspace(db):
    w = Workspace(id=str(uuid4()), name="Demand Empty")
    db.add(w)
    db.flush()

    def override_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_workspace_context] = lambda: WorkspaceContext(
        user_id="u", workspace_id=w.id
    )
    try:
        with TestClient(app) as client:
            r = client.get("/api/market/demand")
            assert r.status_code == 200
            body = r.json()
            assert body["taxonomy_version"] == TAXONOMY_VERSION
            assert body["themes"] == []
            assert body["channels_with_demand"] == 0

            r = client.get("/api/market/map")
            assert r.status_code == 200
            assert "not recommendations" in r.json()["note"].lower()
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        db.delete(w)
        db.commit()
