"""Integration: Market API is workspace-scoped."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.config import get_settings
from app.db.session import get_db
from app.ingestion.persist import new_id, upsert_video
from app.main import app
from app.market.constants import TAXONOMY_VERSION
from app.models import Channel, ChannelMarketCohort, Video, VideoPerformanceMetric, Workspace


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


def _ws(db, name: str) -> Workspace:
    w = Workspace(id=str(uuid4()), name=name)
    db.add(w)
    db.flush()
    return w


def _seed_channel_with_video(db, workspace_id: str, yt_ch: str, yt_vid: str, title: str):
    settings = get_settings()
    collected = datetime.now(timezone.utc)
    ch = Channel(
        id=new_id(),
        workspace_id=workspace_id,
        youtube_channel_id=yt_ch,
        title=title,
        subscriber_count=100,
        hidden_subscriber_count=False,
        video_count=1,
        view_count=1000,
    )
    db.add(ch)
    db.flush()
    video = upsert_video(
        db,
        ch,
        {
            "youtube_video_id": yt_vid,
            "title": f"{title} video",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 5000,
            "like_count": 10,
            "comment_count": 0,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    db.add(
        VideoPerformanceMetric(
            id=new_id(),
            video_id=video.id,
            reference_group="all_longform",
            relative_performance=2.5,
            percentile_rank=90.0,
            performance_bucket="breakout",
            calculation_version=settings.calculation_version,
            calculated_at=collected,
        )
    )
    db.flush()
    return ch, video


@pytest.mark.integration
def test_market_overview_and_videos_scoped(db):
    a = _ws(db, "Market A")
    b = _ws(db, "Market B")
    ca, va = _seed_channel_with_video(db, a.id, "UCmarketa0000001", "vidMarkA00001", "Alpha")
    cb, vb = _seed_channel_with_video(db, b.id, "UCmarketb0000001", "vidMarkB00001", "Beta")
    db.flush()

    def override_db():
        try:
            yield db
        finally:
            pass

    def ctx_a():
        return WorkspaceContext(user_id="u-a", workspace_id=a.id)

    def ctx_b():
        return WorkspaceContext(user_id="u-b", workspace_id=b.id)

    app.dependency_overrides[get_db] = override_db
    try:
        app.dependency_overrides[get_workspace_context] = ctx_a
        with TestClient(app) as client:
            r = client.get("/api/market/overview")
            assert r.status_code == 200
            body = r.json()
            assert body["channels_total"] == 1
            assert body["longform_with_perf"] == 1
            assert body["taxonomy_version"] == TAXONOMY_VERSION

            r = client.get("/api/market/videos")
            assert r.status_code == 200
            vids = r.json()
            assert vids["total"] == 1
            assert vids["items"][0]["video_id"] == va.id
            assert vids["items"][0]["channel_id"] == ca.id

            r = client.get("/api/market/outliers")
            assert r.status_code == 200
            assert r.json()["total"] == 1

            r = client.put(
                "/api/market/channel-cohorts",
                json={"assignments": [{"channel_id": ca.id, "cohort": "market_leader"}]},
            )
            assert r.status_code == 200
            assert r.json()["items"][0]["cohort"] == "market_leader"

            r = client.put(
                "/api/market/channel-cohorts",
                json={"assignments": [{"channel_id": cb.id, "cohort": "control"}]},
            )
            assert r.status_code == 404

        app.dependency_overrides[get_workspace_context] = ctx_b
        with TestClient(app) as client:
            r = client.get("/api/market/overview")
            assert r.status_code == 200
            assert r.json()["channels_total"] == 1
            r = client.get("/api/market/videos")
            assert r.status_code == 200
            items = r.json()["items"]
            assert len(items) == 1
            assert items[0]["video_id"] == vb.id
            assert items[0]["channel_id"] == cb.id
            assert va.id not in {i["video_id"] for i in items}
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_workspace_context, None)
        # PUT may have committed; scrub fixtures so the shared DB stays clean
        for w in (a, b):
            chs = db.query(Channel).filter(Channel.workspace_id == w.id).all()
            for ch in chs:
                vids = db.query(Video).filter(Video.channel_id == ch.id).all()
                ids = [v.id for v in vids]
                if ids:
                    db.query(VideoPerformanceMetric).filter(
                        VideoPerformanceMetric.video_id.in_(ids)
                    ).delete(synchronize_session=False)
                    db.query(Video).filter(Video.id.in_(ids)).delete(synchronize_session=False)
                db.query(ChannelMarketCohort).filter(
                    ChannelMarketCohort.channel_id == ch.id
                ).delete(synchronize_session=False)
                db.delete(ch)
            db.delete(w)
        db.commit()
