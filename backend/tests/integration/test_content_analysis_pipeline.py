from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.content.pipeline import analyze_one, enqueue_for_videos, list_eligible_videos
from app.ingestion.persist import new_id, now_utc, upsert_channel, upsert_video
from app.models import ContentAnalysisChunk, ContentAnalysisRun, IngestionJob, Transcript, TranscriptSegment


pytestmark = pytest.mark.integration

YT = "UCfwtest000000000001"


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
    # Ensure prior failed runs don't collide
    session.execute(text("DELETE FROM content_structure_sections WHERE run_id IN (SELECT id FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%'))"))
    session.execute(text("DELETE FROM content_structure_summaries WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM content_analysis_chunks WHERE run_id IN (SELECT id FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%'))"))
    session.execute(text("DELETE FROM api_raw_responses WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM provider_runs WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM transcript_segments WHERE transcript_id IN (SELECT id FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%'))"))
    session.execute(text("DELETE FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidFW%'"))
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidFW%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT})
    session.commit()
    yield session
    session.rollback()
    session.execute(text("DELETE FROM content_structure_sections WHERE run_id IN (SELECT id FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%'))"))
    session.execute(text("DELETE FROM content_structure_summaries WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM content_analysis_chunks WHERE run_id IN (SELECT id FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%'))"))
    session.execute(text("DELETE FROM api_raw_responses WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM provider_runs WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM transcript_segments WHERE transcript_id IN (SELECT id FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%'))"))
    session.execute(text("DELETE FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFW%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidFW%'"))
    session.execute(text("UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": YT})
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidFW%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": YT})
    session.commit()
    session.close()
    engine.dispose()


def _setup(db):
    settings = get_settings()
    collected = datetime(2026, 9, 5, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Framework Fixture",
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
            "youtube_video_id": "vidFW0001",
            "title": "Long one",
            "published_at": collected,
            "duration_seconds": 1200,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 2,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    t = Transcript(
        id=new_id(),
        video_id=video.id,
        provider="test",
        status="complete",
        full_text=" ".join(["word"] * 200),
        word_count=200,
        segment_count=4,
        quality_status="excellent",
        retrieved_at=now_utc(),
    )
    db.add(t)
    db.flush()
    for i in range(4):
        db.add(
            TranscriptSegment(
                id=new_id(),
                transcript_id=t.id,
                segment_index=i,
                start_seconds=float(i * 10),
                end_seconds=float(i * 10 + 9),
                duration_seconds=9.0,
                text=" ".join(["word"] * 40),
            )
        )
    db.commit()
    return channel, video, t


def test_analyze_enqueues_and_completes_with_chunks(db):
    channel, video, _t = _setup(db)
    assert len(list_eligible_videos(db, channel.id)) == 1
    jobs = enqueue_for_videos(db, channel.id, [video.id])
    assert len(jobs) == 1

    class FakeClaude:
        def complete_json(self, *, system, user, model):
            import json

            return (
                json.dumps(
                    {
                        "archetype": "ladder",
                        "archetype_rationale": "r",
                        "sections": [
                            {
                                "role": "hook",
                                "start_seconds": 0,
                                "end_seconds": 5,
                                "function_text": "open",
                                "devices": ["question"],
                                "evidence_quote": "hello",
                                "evidence_start": 0,
                                "evidence_end": 2,
                            }
                        ],
                    }
                ),
                {"input_tokens": 10, "output_tokens": 5},
            )

    analyze_one(db, jobs[0], client=FakeClaude())
    db.refresh(jobs[0])
    assert jobs[0].status == "completed"
    assert jobs[0].item_count >= 1
    run = db.query(ContentAnalysisRun).filter_by(video_id=video.id).one()
    assert run.status == "completed"
    assert run.chunk_count >= 1
    chunks = db.query(ContentAnalysisChunk).filter_by(run_id=run.id).all()
    assert len(chunks) == run.chunk_count


def test_analyze_hash_skip_on_second_enqueue(db):
    channel, video, _t = _setup(db)

    class FakeClaude:
        def complete_json(self, *, system, user, model):
            import json

            return (
                json.dumps(
                    {
                        "archetype": "playbook",
                        "archetype_rationale": "r",
                        "sections": [
                            {
                                "role": "body",
                                "start_seconds": 0,
                                "end_seconds": 10,
                                "function_text": "mid",
                                "devices": [],
                                "evidence_quote": "mid quote",
                                "evidence_start": 0,
                                "evidence_end": 2,
                            }
                        ],
                    }
                ),
                {"input_tokens": 10, "output_tokens": 5},
            )

    jobs1 = enqueue_for_videos(db, channel.id, [video.id])
    analyze_one(db, jobs1[0], client=FakeClaude())
    jobs2 = enqueue_for_videos(db, channel.id, [video.id])
    assert jobs2 == []
    # force re-run
    jobs3 = enqueue_for_videos(db, channel.id, [video.id], force=True)
    assert len(jobs3) == 1
    analyze_one(db, jobs3[0], client=FakeClaude())
    db.refresh(jobs3[0])
    assert jobs3[0].status == "completed"
