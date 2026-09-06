from __future__ import annotations

import json
from datetime import datetime, timezone
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import text

from app.config import get_settings
from app.ingestion.persist import new_id, now_utc, upsert_channel, upsert_video
from app.models import IngestionJob, ThumbnailAnalysis, ThumbnailAsset
from app.thumbnails.extract import PROMPT_VERSION
from app.thumbnails.pipeline import (
    analyze_one,
    enqueue_analyze_for_videos,
    thumbnail_model,
)


pytestmark = pytest.mark.integration

YT = "UCthumbanal000000001"


def _jpeg(color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="JPEG")
    return buf.getvalue()


class FakeVision:
    def complete_json_with_image(self, **kwargs):
        payload = {
            "visible_text": "BUY",
            "text_word_count": 1,
            "text_char_count": 3,
            "numbers_present": False,
            "currency_present": False,
            "percent_present": False,
            "face_present": False,
            "face_count": 0,
            "logo_present": True,
            "brand_count": 1,
            "primary_brands": ["ACME"],
            "primary_subject": "company_logo",
            "secondary_subjects": [],
            "layout": "subject_plus_logo",
            "split_screen": False,
            "visual_conflict": "none",
            "primary_emotion": "curiosity",
            "secondary_emotions": [],
            "primary_archetype": "minimal_curiosity",
            "secondary_archetype": None,
            "title_thumb_relationship": "complementary",
            "confidence": 0.8,
            "evidence_notes": "logo center",
        }
        return json.dumps(payload), {"input_tokens": 10, "output_tokens": 20}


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
            "DELETE FROM thumbnail_analyses WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidAN%')"
        )
    )
    session.execute(
        text(
            "DELETE FROM thumbnail_assets WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidAN%')"
        )
    )
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidAN%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidAN%'"))
    session.execute(
        text(
            "DELETE FROM provider_runs WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidAN%')"
        )
    )
    session.execute(
        text(
            "UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidAN%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT})
    session.commit()
    yield session
    session.rollback()
    session.execute(
        text(
            "DELETE FROM thumbnail_analyses WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidAN%')"
        )
    )
    session.execute(
        text(
            "DELETE FROM thumbnail_assets WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidAN%')"
        )
    )
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidAN%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidAN%'"))
    session.execute(
        text(
            "DELETE FROM provider_runs WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidAN%')"
        )
    )
    session.execute(
        text(
            "UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidAN%'"))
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
            "title": "Thumb Analyze Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 100,
        },
        collected_at=collected,
    )
    video = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": "vidAN0001",
            "title": "Analyze video",
            "published_at": collected,
            "duration_seconds": 1200,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 2,
            "privacy_status": "public",
            "thumbnail_url": "https://i.ytimg.com/vi/vidAN0001/maxresdefault.jpg",
        },
        collected_at=collected,
        settings=settings,
    )
    jpeg = _jpeg()
    asset = ThumbnailAsset(
        id=new_id(),
        video_id=video.id,
        channel_id=channel.id,
        source_url="https://i.ytimg.com/vi/vidAN0001/hqdefault.jpg",
        image_bytes=jpeg,
        width=8,
        height=8,
        file_format="jpeg",
        file_size=len(jpeg),
        image_hash="a" * 64,
        retrieved_at=now_utc(),
        source="youtube_cdn",
        status="stored",
        error=None,
        is_current=True,
        version=1,
        created_at=now_utc(),
    )
    # use real hash
    from app.thumbnails.acquire import image_hash

    asset.image_hash = image_hash(jpeg)
    db.add(asset)
    db.commit()
    return channel, video, asset


def test_analyze_then_skip(db):
    channel, video, asset = _setup(db)
    client = FakeVision()
    jobs = enqueue_analyze_for_videos(db, channel.id, [video.id])
    assert len(jobs) == 1
    job = db.get(IngestionJob, jobs[0].id)
    assert job is not None
    analyze_one(db, job, client=client)
    db.refresh(job)
    assert job.status == "completed"
    rows = db.query(ThumbnailAnalysis).filter_by(video_id=video.id, status="completed").all()
    assert len(rows) == 1
    assert rows[0].primary_subject == "company_logo"
    assert rows[0].text_density == "minimal"
    assert rows[0].prompt_version == PROMPT_VERSION
    assert rows[0].model == thumbnail_model()
    assert rows[0].asset_id == asset.id

    again = enqueue_analyze_for_videos(db, channel.id, [video.id], force=False)
    assert again == []

    forced = enqueue_analyze_for_videos(db, channel.id, [video.id], force=True)
    assert len(forced) == 1
    analyze_one(db, db.get(IngestionJob, forced[0].id), client=client)
    assert db.query(ThumbnailAnalysis).filter_by(video_id=video.id, status="completed").count() == 2
