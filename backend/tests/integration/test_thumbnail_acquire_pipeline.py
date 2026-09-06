from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO

import httpx
import pytest
from PIL import Image
from sqlalchemy import text

from app.config import get_settings
from app.ingestion.persist import upsert_channel, upsert_video
from app.models import IngestionJob, ThumbnailAsset
from app.thumbnails.acquire import image_hash
from app.thumbnails.pipeline import enqueue_for_videos, fetch_one, list_eligible_videos


pytestmark = pytest.mark.integration

YT = "UCthumbtest00000000001"


def _jpeg(color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="JPEG")
    return buf.getvalue()


class _Transport(httpx.BaseTransport):
    def __init__(self, mapping: dict[str, tuple[int, bytes]]):
        self.mapping = mapping
        self.hits: list[str] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.hits.append(url)
        status, body = self.mapping.get(url, (404, b""))
        headers = {"content-type": "image/jpeg"} if status == 200 else {}
        return httpx.Response(status, content=body, headers=headers, request=request)


@pytest.fixture
def db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models import Base

    url = get_settings().database_url
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("Postgres is not running")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.execute(
        text(
            "DELETE FROM thumbnail_assets WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidTH%')"
        )
    )
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidTH%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidTH%'"))
    session.execute(text("UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": YT})
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidTH%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT})
    session.commit()
    yield session
    session.rollback()
    session.execute(
        text(
            "DELETE FROM thumbnail_assets WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidTH%')"
        )
    )
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidTH%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidTH%'"))
    session.execute(text("UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": YT})
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidTH%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT})
    session.commit()
    session.close()
    engine.dispose()


def _setup(db):
    settings = get_settings()
    collected = datetime(2026, 9, 6, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Thumb Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 100,
        },
        collected_at=collected,
    )
    primary = "https://i.ytimg.com/vi/vidTH0001/maxresdefault.jpg"
    video = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": "vidTH0001",
            "title": "Thumb video",
            "published_at": collected,
            "duration_seconds": 1200,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 2,
            "privacy_status": "public",
            "thumbnail_url": primary,
        },
        collected_at=collected,
        settings=settings,
    )
    db.commit()
    return channel, video, primary


def test_fetch_fallback_store_skip_and_version(db):
    channel, video, primary = _setup(db)
    assert list_eligible_videos(db, channel.id)
    jpeg1 = _jpeg((10, 20, 30))
    jpeg2 = _jpeg((200, 100, 50))
    hq = "https://i.ytimg.com/vi/vidTH0001/hqdefault.jpg"
    transport = _Transport({primary: (404, b""), hq: (200, jpeg1)})
    client = httpx.Client(transport=transport)

    jobs = enqueue_for_videos(db, channel.id, [video.id])
    assert len(jobs) == 1
    job = db.get(IngestionJob, jobs[0].id)
    assert job is not None
    fetch_one(db, job, client=client)
    db.refresh(job)
    assert job.status == "completed"
    assets = db.query(ThumbnailAsset).filter_by(video_id=video.id).all()
    assert len(assets) == 1
    assert assets[0].is_current is True
    assert assets[0].version == 1
    assert assets[0].image_hash == image_hash(jpeg1)
    assert assets[0].source_url == hq
    # videos.thumbnail_url unchanged
    db.refresh(video)
    assert video.thumbnail_url == primary

    # already stored → no enqueue unless force
    assert enqueue_for_videos(db, channel.id, [video.id]) == []

    # force + same bytes → hash-skip, no new version
    job2 = enqueue_for_videos(db, channel.id, [video.id], force=True)[0]
    fetch_one(db, job2, client=client)
    db.refresh(job2)
    assert job2.status == "completed"
    assert (job2.progress or {}).get("skipped_count") == 1
    assert db.query(ThumbnailAsset).filter_by(video_id=video.id).count() == 1

    # force + different bytes → version 2
    transport.mapping[hq] = (200, jpeg2)
    job3 = enqueue_for_videos(db, channel.id, [video.id], force=True)[0]
    fetch_one(db, job3, client=client)
    rows = (
        db.query(ThumbnailAsset)
        .filter_by(video_id=video.id)
        .order_by(ThumbnailAsset.version.asc())
        .all()
    )
    assert len(rows) == 2
    assert rows[0].is_current is False
    assert rows[1].is_current is True
    assert rows[1].version == 2
    assert rows[1].image_hash == image_hash(jpeg2)
    client.close()


def test_image_endpoint(db):
    from fastapi.testclient import TestClient

    from app.main import create_app

    channel, video, primary = _setup(db)
    jpeg1 = _jpeg()
    transport = _Transport({primary: (200, jpeg1)})
    client = httpx.Client(transport=transport)
    job = enqueue_for_videos(db, channel.id, [video.id])[0]
    fetch_one(db, job, client=client)
    client.close()
    asset = db.query(ThumbnailAsset).filter_by(video_id=video.id, is_current=True).one()

    app = create_app()
    # Avoid starting background worker side effects colliding — TestClient still runs lifespan.
    with TestClient(app) as tc:
        res = tc.get(f"/api/channels/{channel.id}/thumbnails/assets/{asset.id}/image")
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("image/")
        assert res.content == jpeg1
