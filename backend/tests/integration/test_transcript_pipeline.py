from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.config import get_settings
from app.ingestion.persist import new_id, upsert_channel, upsert_video
from app.models import ApiRawResponse, IngestionJob, ProviderRun, Transcript, TranscriptSegment
from app.transcripts.pipeline import enqueue_for_channel, fetch_one
from app.transcripts.provider import ProviderResult


pytestmark = pytest.mark.integration

ITEM = json.loads(Path("tests/fixtures/apify_johnvc_item.json").read_text())


def _covering_item(video_id: str, duration: int = 1200) -> dict:
    filler = "the company began in the market and the people were already there"
    timestamped = [
        {"text": filler, "start": float(start), "duration": 5.0} for start in range(0, duration - 5, 5)
    ]
    return {
        **ITEM,
        "video_id": video_id,
        "success": True,
        "timestamped": timestamped,
        "total_seconds": float(duration),
        "video_duration_seconds": duration,
    }


class FakeApify:
    def __init__(self, items_by_id: dict[str, list[dict]] | None = None, fail_ids: set[str] | None = None) -> None:
        self.items_by_id = items_by_id or {}
        self.fail_ids = fail_ids or set()
        self.called: list[str] = []

    def get_transcript(self, video_id: str) -> ProviderResult:
        self.called.append(video_id)
        if video_id in self.fail_ids:
            raise RuntimeError("boom")
        if video_id in self.items_by_id:
            items = self.items_by_id[video_id]
        else:
            items = [_covering_item(video_id)]
        return ProviderResult(
            video_id=video_id,
            items=items,
            run_id="run-fake",
            runtime_seconds=1.2,
            estimated_cost_usd=0.00003,
            videos_requested=1,
            videos_successful=1 if items and items[0].get("success") else 0,
            videos_failed=0 if items and items[0].get("success") else 1,
        )

    def get_transcripts(self, video_ids):
        return [self.get_transcript(v) for v in video_ids]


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
    cid = "UCtranscripttest00000001"
    session.rollback()
    session.execute(text("DELETE FROM transcript_segments WHERE transcript_id IN (SELECT id FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)))"), {"cid": cid})
    session.execute(text("DELETE FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM provider_runs WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM api_raw_responses WHERE item_id LIKE 'vidTRANS%'"))
    session.execute(text("DELETE FROM api_usage WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM video_snapshots WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("DELETE FROM channel_baselines WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("DELETE FROM channel_snapshots WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidTRANS%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": cid})
    session.commit()
    session.close()
    engine.dispose()


def _channel_with_videos(db):
    settings = get_settings()
    collected = datetime(2026, 9, 1, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": "UCtranscripttest00000001",
            "title": "Transcript Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 3,
            "view_count": 100,
        },
        collected_at=collected,
    )
    videos = []
    for yid, title, dur in [
        ("vidTRANS0001", "Long one", 1200),
        ("vidTRANS0002", "Long two", 900),
        ("vidTRANS0003", "Short clip", 30),
    ]:
        videos.append(
            upsert_video(
                db,
                channel,
                {
                    "youtube_video_id": yid,
                    "title": title,
                    "published_at": collected,
                    "duration_seconds": dur,
                    "view_count": 1000,
                    "privacy_status": "public",
                },
                collected_at=collected,
                settings=settings,
            )
        )
    db.commit()
    return channel, videos


def test_fetch_stores_raw_segments_and_quality(db):
    channel, videos = _channel_with_videos(db)
    long1 = videos[0]
    job = IngestionJob(
        id=new_id(),
        job_type="fetch_transcript",
        status="pending",
        channel_id=channel.id,
        input_ref=long1.youtube_video_id,
        provider="apify",
        progress={"video_id": long1.id, "youtube_video_id": long1.youtube_video_id},
    )
    db.add(job)
    db.commit()

    fake = FakeApify()
    fetch_one(db, job, provider=fake)
    db.refresh(job)
    assert job.status == "completed"

    t = db.query(Transcript).filter_by(video_id=long1.id).one()
    assert t.language == "en"
    assert t.is_auto_generated is True
    assert t.raw_payload["success"] is True
    assert t.keywords == ["Story of YouTube", "youtube documentary", "youtube"]
    assert t.categories == ["Education"]
    segs = db.query(TranscriptSegment).filter_by(transcript_id=t.id).order_by(TranscriptSegment.segment_index).all()
    assert segs[0].text.startswith("the company began")
    assert segs[0].start_seconds == 0.0
    assert not any(s.text == "[Music]" for s in segs)
    db.query(ApiRawResponse).filter_by(ingestion_job_id=job.id, provider="apify").one()
    run = db.query(ProviderRun).filter_by(ingestion_job_id=job.id).one()
    assert run.estimated_cost_usd == 0.00003

    job2 = IngestionJob(
        id=new_id(),
        job_type="fetch_transcript",
        status="pending",
        channel_id=channel.id,
        input_ref=long1.youtube_video_id,
        provider="apify",
        progress={"video_id": long1.id},
    )
    db.add(job2)
    db.commit()
    fetch_one(db, job2, provider=fake)
    db.refresh(job2)
    assert job2.status == "completed"
    assert (job2.progress or {}).get("reason") == "already_have_good_transcript"
    assert fake.called == [long1.youtube_video_id]


def test_failure_on_one_video_does_not_stop_the_other(db):
    channel, videos = _channel_with_videos(db)
    jobs = enqueue_for_channel(db, channel.id, mode="missing")
    long_jobs = [j for j in jobs if j.input_ref.startswith("vidTRANS000")]
    assert len(long_jobs) == 2

    fake = FakeApify(fail_ids={"vidTRANS0001"})
    fetch_one(db, long_jobs[0], provider=fake)
    fetch_one(db, long_jobs[1], provider=fake)
    db.refresh(long_jobs[0])
    db.refresh(long_jobs[1])
    statuses = {long_jobs[0].input_ref: long_jobs[0].status, long_jobs[1].input_ref: long_jobs[1].status}
    assert statuses["vidTRANS0001"] == "failed"
    assert statuses["vidTRANS0002"] == "completed"


def test_unavailable_is_flagged(db):
    channel, videos = _channel_with_videos(db)
    video = videos[0]
    job = IngestionJob(
        id=new_id(),
        job_type="fetch_transcript",
        status="pending",
        channel_id=channel.id,
        input_ref=video.youtube_video_id,
        provider="apify",
        progress={"video_id": video.id, "force": True},
    )
    db.add(job)
    db.commit()
    fake = FakeApify(
        items_by_id={
            video.youtube_video_id: [
                {
                    "success": False,
                    "error_message": "No transcript available",
                    "video_id": video.youtube_video_id,
                }
            ]
        }
    )
    fetch_one(db, job, provider=fake)
    db.refresh(job)
    assert job.status == "unavailable"
    t = db.query(Transcript).filter_by(video_id=video.id).one()
    assert t.status == "unavailable"
    assert t.quality_status == "unavailable"
