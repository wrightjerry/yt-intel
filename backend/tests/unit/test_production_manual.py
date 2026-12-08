"""Unit tests for manual topic → production entry."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.models import OpportunityCandidate, ProductionProject, Workspace
from app.production.constants import SOURCE_KIND_MANUAL
from app.production.context import pack_manual_context
from app.production.manual import (
    create_project_from_topic,
    fallback_manual_search_queries,
    is_manual_project,
)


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


def _cleanup(db, workspace_id: str):
    db.query(ProductionProject).filter(ProductionProject.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(OpportunityCandidate).filter(
        OpportunityCandidate.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    w = db.get(Workspace, workspace_id)
    if w:
        db.delete(w)
    db.commit()


def test_fallback_manual_search_queries_includes_title_and_angle():
    qs = fallback_manual_search_queries(
        "Why credit card debt feels endless",
        "psychology of minimum payments",
    )
    assert 1 <= len(qs) <= 5
    assert qs[0] == "Why credit card debt feels endless"
    joined = " ".join(qs).lower()
    assert "minimum" in joined or "psychology" in joined or "statistics" in joined


def test_create_project_from_topic_rejects_short_title(db):
    wid = str(uuid4())
    db.add(Workspace(id=wid, name="Manual short"))
    db.commit()
    try:
        with pytest.raises(ValueError, match="title"):
            create_project_from_topic(db, wid, title="Short", angle=None)
    finally:
        _cleanup(db, wid)


def test_create_project_from_topic_sets_manual_metadata(db):
    wid = str(uuid4())
    db.add(Workspace(id=wid, name="Manual create"))
    db.commit()
    try:
        project = create_project_from_topic(
            db,
            wid,
            title="Why credit card debt feels endless",
            angle="  Focus on psychology of minimum payments  ",
        )
        assert project.workspace_id == wid
        assert project.title_snapshot == "Why credit card debt feels endless"
        assert (project.metadata_json or {}).get("entry") == "manual"
        assert (project.metadata_json or {}).get("manual_angle") == (
            "Focus on psychology of minimum payments"
        )

        opp = db.get(OpportunityCandidate, project.opportunity_candidate_id)
        assert opp is not None
        assert opp.primary_source_kind == SOURCE_KIND_MANUAL
        assert opp.primary_source_ref == f"manual:{opp.id}"
        assert opp.angle_text == "Focus on psychology of minimum payments"
        assert opp.evidence_n == 0
    finally:
        _cleanup(db, wid)


def test_create_project_from_topic_blank_angle_becomes_null(db):
    wid = str(uuid4())
    db.add(Workspace(id=wid, name="Manual blank angle"))
    db.commit()
    try:
        project = create_project_from_topic(
            db, wid, title="Enough characters in title", angle="   "
        )
        opp = db.get(OpportunityCandidate, project.opportunity_candidate_id)
        assert opp is not None
        assert opp.angle_text is None
        assert (project.metadata_json or {}).get("manual_angle") == ""
    finally:
        _cleanup(db, wid)


def test_is_manual_project_and_pack_skips_workspace_competitors(db):
    wid = str(uuid4())
    db.add(Workspace(id=wid, name="Manual pack"))
    db.commit()
    try:
        project = create_project_from_topic(
            db, wid, title="Enough characters for pack test", angle="angle notes"
        )
        opp = db.get(OpportunityCandidate, project.opportunity_candidate_id)
        assert is_manual_project(project, opp) is True
        ctx = pack_manual_context(db, wid, project, opp)
        assert ctx["entry"] == "manual"
        assert ctx["recent_competitor_titles"] == []
        assert ctx["channel_count"] == 0
        assert ctx["opportunity"]["title"] == "Enough characters for pack test"
        assert ctx["evidence"] == []
    finally:
        _cleanup(db, wid)
