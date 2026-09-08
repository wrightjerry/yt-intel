from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.auth.ownership import require_channel, require_job, require_video
from app.models import Channel, IngestionJob, LEGACY_WORKSPACE_ID, Video, Workspace


def _ws(db, name="Test"):
    w = Workspace(id=str(uuid4()), name=name)
    db.add(w)
    db.flush()
    return w


@pytest.fixture()
def db_session():
    from app.db.session import get_session_factory

    Session = get_session_factory()
    session = Session()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


@pytest.mark.integration
def test_require_channel_404_other_workspace(db_session):
    a = _ws(db_session, "A")
    b = _ws(db_session, "B")
    ch = Channel(
        id=str(uuid4()),
        workspace_id=a.id,
        youtube_channel_id="UCtestrequire001",
        title="Owned by A",
    )
    db_session.add(ch)
    db_session.flush()

    got = require_channel(db_session, a.id, ch.id)
    assert got.id == ch.id

    with pytest.raises(HTTPException) as exc:
        require_channel(db_session, b.id, ch.id)
    assert exc.value.status_code == 404


@pytest.mark.integration
def test_same_youtube_id_two_workspaces(db_session):
    a = _ws(db_session, "A")
    b = _ws(db_session, "B")
    yt = "UCdupchannel0001"
    ca = Channel(id=str(uuid4()), workspace_id=a.id, youtube_channel_id=yt, title="A copy")
    cb = Channel(id=str(uuid4()), workspace_id=b.id, youtube_channel_id=yt, title="B copy")
    db_session.add_all([ca, cb])
    db_session.flush()
    assert require_channel(db_session, a.id, ca.id).title == "A copy"
    assert require_channel(db_session, b.id, cb.id).title == "B copy"
