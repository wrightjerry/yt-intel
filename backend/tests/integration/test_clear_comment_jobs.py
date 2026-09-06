from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.comments.pipeline import clear_settled_comment_jobs, list_comment_jobs
from app.config import get_settings
from app.ingestion.persist import new_id, upsert_channel
from app.models import IngestionJob


pytestmark = pytest.mark.integration

YT_CHANNEL = "UCjobcleartest0000001"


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


def _job(channel_id: str, *, status: str, job_type: str = "classify_comments") -> IngestionJob:
    return IngestionJob(
        id=new_id(),
        job_type=job_type,
        status=status,
        channel_id=channel_id,
        input_ref="vidCLEAR0001",
        provider="anthropic",
    )


def test_clear_settled_comment_jobs_leaves_live_jobs(db):
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT_CHANNEL,
            "title": "Clear Fixture",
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
    drop_done = _job(channel.id, status="completed", job_type="fetch_comments")
    other_type = _job(channel.id, status="failed", job_type="fetch_transcript")
    db.add_all([keep_pending, keep_running, keep_retrying, drop_failed, drop_done, other_type])
    db.commit()

    cleared = clear_settled_comment_jobs(db, channel.id)

    assert cleared == 2
    visible = {row.id: row.status for row in list_comment_jobs(db, channel.id)}
    assert visible[keep_pending.id] == "pending"
    assert visible[keep_running.id] == "running"
    assert visible[keep_retrying.id] == "retrying"
    assert drop_failed.id not in visible
    assert drop_done.id not in visible
    assert other_type.id not in visible
    by_id = {row.id: row.status for row in db.query(IngestionJob).filter_by(channel_id=channel.id).all()}
    assert by_id[drop_failed.id] == "cleared"
    assert by_id[drop_done.id] == "cleared"
    assert by_id[other_type.id] == "failed"
