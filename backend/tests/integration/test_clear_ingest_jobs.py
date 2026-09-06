from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.ingestion.persist import new_id, upsert_channel
from app.ingestion.pipeline import clear_settled_ingest_jobs, list_ingest_jobs, list_open_jobs
from app.models import IngestionJob


pytestmark = pytest.mark.integration

YT_CHANNEL = "UCingestcleartest00001"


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
    yield session
    session.rollback()
    session.execute(
        text(
            "DELETE FROM ingestion_jobs WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT_CHANNEL},
    )
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT_CHANNEL})
    session.commit()
    session.close()
    engine.dispose()


def _job(channel_id: str, *, status: str, job_type: str = "ingest_channel") -> IngestionJob:
    return IngestionJob(
        id=new_id(),
        job_type=job_type,
        status=status,
        channel_id=channel_id,
        input_ref=YT_CHANNEL,
        provider="youtube",
    )


def test_clear_settled_ingest_jobs_leaves_live_and_other_types(db):
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT_CHANNEL,
            "title": "Ingest Clear Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 100,
        },
        collected_at=datetime(2026, 9, 4, tzinfo=timezone.utc),
    )
    keep_pending = _job(channel.id, status="pending")
    keep_running = _job(channel.id, status="running")
    keep_retrying = _job(channel.id, status="retrying")
    drop_failed = _job(channel.id, status="failed")
    drop_done = _job(channel.id, status="completed")
    drop_partial = _job(channel.id, status="partially_completed")
    other_type = _job(channel.id, status="failed", job_type="fetch_transcript")
    db.add_all(
        [keep_pending, keep_running, keep_retrying, drop_failed, drop_done, drop_partial, other_type]
    )
    db.commit()

    cleared = clear_settled_ingest_jobs(db, channel.id)

    assert cleared == 3
    visible = {row.id: row.status for row in list_ingest_jobs(db, channel.id)}
    assert visible[keep_pending.id] == "pending"
    assert visible[keep_running.id] == "running"
    assert visible[keep_retrying.id] == "retrying"
    assert drop_failed.id not in visible
    assert drop_done.id not in visible
    assert drop_partial.id not in visible
    assert other_type.id not in visible

    open_ids = {row.id for row in list_open_jobs(db, limit=50)}
    assert keep_pending.id in open_ids
    assert keep_running.id in open_ids
    assert keep_retrying.id in open_ids
    assert drop_done.id not in open_ids
