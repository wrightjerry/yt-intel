from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.channels.purge import ChannelBusyError, purge_channel
from app.config import get_settings
from app.ingestion.persist import new_id, upsert_channel, upsert_video
from app.models import Channel, IngestionJob, LEGACY_WORKSPACE_ID, Video, Workspace


pytestmark = pytest.mark.integration

YT = "UCpurgechannel00000001"


def _wipe(session):
    session.execute(
        text(
            "DELETE FROM video_performance_metrics WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM video_snapshots WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM videos WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM channel_baselines WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM channel_snapshots WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM api_raw_responses WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM api_usage WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": YT},
    )
    # Orphans left after purge (job FK nulled)
    session.execute(
        text("DELETE FROM api_usage WHERE endpoint = 'purge_test.quota_keep'"),
    )
    session.execute(
        text(
            "DELETE FROM provider_runs WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": YT},
    )
    session.execute(
        text(
            "DELETE FROM ingestion_jobs WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT})
    session.commit()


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
    # Ensure legacy workspace exists for FK
    if session.get(Workspace, LEGACY_WORKSPACE_ID) is None:
        session.add(Workspace(id=LEGACY_WORKSPACE_ID, name="Legacy"))
        session.commit()
    _wipe(session)
    yield session
    session.rollback()
    _wipe(session)
    session.close()
    engine.dispose()


def test_purge_channel_removes_videos_and_jobs(db):
    settings = get_settings()
    collected = datetime(2026, 9, 9, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Purge Me",
            "subscriber_count": 100,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 1000,
        },
        collected_at=collected,
        workspace_id=LEGACY_WORKSPACE_ID,
    )
    video = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": "vidPURGE0001",
            "title": "One",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 50,
            "like_count": 1,
            "comment_count": 0,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    job = IngestionJob(
        id=new_id(),
        job_type="ingest_channel",
        status="completed",
        workspace_id=LEGACY_WORKSPACE_ID,
        channel_id=channel.id,
        input_ref=YT,
        provider="youtube",
    )
    db.add(job)
    db.commit()
    channel_id = channel.id
    video_id = video.id
    job_id = job.id

    purge_channel(db, channel)
    db.commit()

    assert db.get(Channel, channel_id) is None
    assert db.get(Video, video_id) is None
    assert db.get(IngestionJob, job_id) is None


def test_purge_channel_keeps_api_usage_for_quota(db):
    from app.auth.caps import youtube_units_used
    from app.models import ApiUsage

    collected = datetime(2026, 9, 9, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Quota Keep",
            "subscriber_count": 1,
            "hidden_subscriber_count": False,
            "video_count": 0,
            "view_count": 0,
        },
        collected_at=collected,
        workspace_id=LEGACY_WORKSPACE_ID,
    )
    job = IngestionJob(
        id=new_id(),
        job_type="ingest_channel",
        status="completed",
        workspace_id=LEGACY_WORKSPACE_ID,
        channel_id=channel.id,
        input_ref=YT,
        provider="youtube",
    )
    db.add(job)
    db.flush()
    usage_id = new_id()
    db.add(
        ApiUsage(
            id=usage_id,
            workspace_id=LEGACY_WORKSPACE_ID,
            provider="youtube",
            endpoint="purge_test.quota_keep",
            quota_units=42,
            ok=True,
            status_code=200,
            occurred_at=datetime.now(timezone.utc),
            ingestion_job_id=job.id,
        )
    )
    db.commit()

    before = youtube_units_used(db, workspace_id=LEGACY_WORKSPACE_ID)
    purge_channel(db, channel)
    db.commit()

    row = db.get(ApiUsage, usage_id)
    assert row is not None
    assert row.quota_units == 42
    assert row.ingestion_job_id is None
    assert row.workspace_id == LEGACY_WORKSPACE_ID
    assert youtube_units_used(db, workspace_id=LEGACY_WORKSPACE_ID) == before


def test_purge_channel_blocks_active_jobs(db):
    collected = datetime(2026, 9, 9, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Busy",
            "subscriber_count": 1,
            "hidden_subscriber_count": False,
            "video_count": 0,
            "view_count": 0,
        },
        collected_at=collected,
        workspace_id=LEGACY_WORKSPACE_ID,
    )
    db.add(
        IngestionJob(
            id=new_id(),
            job_type="ingest_channel",
            status="running",
            workspace_id=LEGACY_WORKSPACE_ID,
            channel_id=channel.id,
            input_ref=YT,
            provider="youtube",
        )
    )
    db.commit()

    with pytest.raises(ChannelBusyError):
        purge_channel(db, channel)

    assert db.get(Channel, channel.id) is not None
