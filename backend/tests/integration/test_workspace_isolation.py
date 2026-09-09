from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.auth.ownership import require_channel
from app.comments.pipeline import _upsert_comment
from app.config import get_settings
from app.ingestion.persist import upsert_channel, upsert_video
from app.models import Channel, Comment, Video, Workspace


def _ws(db, name="Test"):
    w = Workspace(id=str(uuid4()), name=name)
    db.add(w)
    db.flush()
    return w


def _channel_payload(youtube_channel_id: str, title: str) -> dict:
    return {
        "youtube_channel_id": youtube_channel_id,
        "title": title,
        "subscriber_count": 1,
        "hidden_subscriber_count": False,
        "video_count": 1,
        "view_count": 1,
    }


def _video_payload(youtube_video_id: str, title: str, *, collected) -> dict:
    return {
        "youtube_video_id": youtube_video_id,
        "title": title,
        "published_at": collected,
        "duration_seconds": 600,
        "view_count": 100,
        "like_count": 1,
        "comment_count": 0,
        "privacy_status": "public",
    }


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


@pytest.mark.integration
def test_same_youtube_video_two_workspaces_private_copies(db_session):
    settings = get_settings()
    collected = datetime.now(timezone.utc)
    a = _ws(db_session, "A")
    b = _ws(db_session, "B")
    yt_ch = "UCprivvid000000001"
    yt_vid = "vidPRIV000001"
    ca = upsert_channel(
        db_session, _channel_payload(yt_ch, "A"), collected_at=collected, workspace_id=a.id
    )
    cb = upsert_channel(
        db_session, _channel_payload(yt_ch, "B"), collected_at=collected, workspace_id=b.id
    )
    va = upsert_video(
        db_session,
        ca,
        _video_payload(yt_vid, "Same YT id", collected=collected),
        collected_at=collected,
        settings=settings,
    )
    vb = upsert_video(
        db_session,
        cb,
        _video_payload(yt_vid, "Same YT id B", collected=collected),
        collected_at=collected,
        settings=settings,
    )
    db_session.flush()
    assert va.id != vb.id
    assert va.channel_id == ca.id
    assert vb.channel_id == cb.id
    assert db_session.query(Video).filter_by(youtube_video_id=yt_vid).count() == 2

    upsert_video(
        db_session,
        cb,
        _video_payload(yt_vid, "B again", collected=collected),
        collected_at=collected,
        settings=settings,
    )
    db_session.flush()
    db_session.refresh(va)
    assert va.channel_id == ca.id
    assert va.title == "Same YT id"


@pytest.mark.integration
def test_same_youtube_comment_two_private_videos(db_session):
    settings = get_settings()
    collected = datetime.now(timezone.utc)
    a = _ws(db_session, "A")
    b = _ws(db_session, "B")
    yt_ch = "UCprivcmt000000001"
    yt_vid = "vidPRIVCMT0001"
    yt_cmt = "UgPrivComment001"
    ca = upsert_channel(
        db_session, _channel_payload(yt_ch, "A"), collected_at=collected, workspace_id=a.id
    )
    cb = upsert_channel(
        db_session, _channel_payload(yt_ch, "B"), collected_at=collected, workspace_id=b.id
    )
    va = upsert_video(
        db_session,
        ca,
        _video_payload(yt_vid, "A vid", collected=collected),
        collected_at=collected,
        settings=settings,
    )
    vb = upsert_video(
        db_session,
        cb,
        _video_payload(yt_vid, "B vid", collected=collected),
        collected_at=collected,
        settings=settings,
    )
    db_session.flush()

    class Row:
        youtube_comment_id = yt_cmt
        parent_youtube_id = None
        author_display_name = "x"
        author_channel_id = "UCx"
        text_raw = "hello"
        like_count = 1
        published_at = collected
        updated_at = collected
        reply_count = 0
        is_reply = False
        source = "youtube"
        raw_payload = {}

    _upsert_comment(db_session, va, Row(), job_id=None)
    _upsert_comment(db_session, vb, Row(), job_id=None)
    db_session.flush()
    rows = db_session.query(Comment).filter_by(youtube_comment_id=yt_cmt).all()
    assert len(rows) == 2
    assert {c.video_id for c in rows} == {va.id, vb.id}
