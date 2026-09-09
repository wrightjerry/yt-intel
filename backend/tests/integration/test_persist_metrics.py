from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.config import get_settings
from app.ingestion.persist import new_id, now_utc, recalculate_channel_metrics, upsert_channel, upsert_video
from app.models import ChannelBaseline, Video, VideoPerformanceMetric, VideoSnapshot
from app.models.workspace import LEGACY_WORKSPACE_ID


pytestmark = pytest.mark.integration


@pytest.fixture
def db():
    from sqlalchemy import create_engine, text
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
    yield session
    session.rollback()
    session.close()
    engine.dispose()


def test_snapshots_are_append_only_and_relative_performance(db):
    settings = get_settings()
    collected = datetime(2026, 8, 31, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": "UCtestchannel00000000001",
            "title": "Fixture Channel",
            "subscriber_count": 100_000,
            "hidden_subscriber_count": False,
            "video_count": 3,
            "view_count": 1_000_000,
            "uploads_playlist_id": "UU1",
        },
        collected_at=collected,
        workspace_id=LEGACY_WORKSPACE_ID,
    )
    rows = [
        ("vid00000001", "Normal video A", 100_000, "PT10M", "2025-01-01T00:00:00+00:00"),
        ("vid00000002", "Average video B", 100_000, "PT10M", "2025-02-01T00:00:00+00:00"),
        ("vid00000003", "Breakout: The $1 Collapse of X", 400_000, "PT10M", "2025-03-01T00:00:00+00:00"),
        ("vid00000004", "Short clip", 50_000, "PT30S", "2025-04-01T00:00:00+00:00"),
    ]
    videos = []
    for yid, title, views, dur, published in rows:
        from app.metrics.duration import parse_iso8601_duration
        from datetime import datetime as dt

        v = upsert_video(
            db,
            channel,
            {
                "youtube_video_id": yid,
                "title": title,
                "published_at": dt.fromisoformat(published),
                "duration_iso": dur,
                "duration_seconds": parse_iso8601_duration(dur),
                "view_count": views,
                "like_count": 10,
                "comment_count": 5,
                "privacy_status": "public",
            },
            collected_at=collected,
            settings=settings,
        )
        from app.ingestion.persist import insert_video_snapshot

        insert_video_snapshot(db, v, job_id=None, observed_at=collected, subscriber_count=100_000)
        videos.append(v)

    # second snapshot must not overwrite
    from app.ingestion.persist import insert_video_snapshot
    from datetime import timedelta

    later = collected + timedelta(days=1)
    insert_video_snapshot(db, videos[0], job_id=None, observed_at=later, subscriber_count=101_000)
    db.flush()

    snaps = db.query(VideoSnapshot).filter_by(video_id=videos[0].id).all()
    assert len(snaps) == 2

    recalculate_channel_metrics(db, channel, settings)
    db.flush()

    breakout = db.query(Video).filter_by(youtube_video_id="vid00000003").one()
    perf = (
        db.query(VideoPerformanceMetric)
        .filter_by(video_id=breakout.id, reference_group="all_longform", calculation_version=settings.calculation_version)
        .one()
    )
    # long-form views: 100k, 100k, 400k → median 100k → 4.0x breakout
    assert perf.relative_performance == 4.0
    assert perf.performance_bucket == "breakout"

    short = db.query(Video).filter_by(youtube_video_id="vid00000004").one()
    assert short.is_short is True
    short_perf = (
        db.query(VideoPerformanceMetric)
        .filter_by(video_id=short.id, reference_group="all_longform")
        .one_or_none()
    )
    assert short_perf is None

    baseline = (
        db.query(ChannelBaseline)
        .filter_by(channel_id=channel.id, reference_group="all_longform")
        .one()
    )
    assert baseline.median_views == 100_000
    assert baseline.video_count == 3
