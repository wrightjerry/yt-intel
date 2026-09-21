from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.content.pipeline import analyze_one, coverage_for_channel, enqueue_for_videos, list_eligible_videos
from app.ingestion.persist import new_id, now_utc, upsert_channel, upsert_video
from app.models import (
    ContentAnalysisRun,
    ContentStructureSection,
    ContentStructureSummary,
    Transcript,
    TranscriptSegment,
    Workspace,
)
from app.models.workspace import LEGACY_WORKSPACE_ID


pytestmark = pytest.mark.integration

YT = "UCfwstruct00000000001"


class FakeClaude:
    def complete_json(self, *, system, user, model):
        return (
            json.dumps(
                {
                    "archetype": "ladder",
                    "archetype_rationale": "levels",
                    "sections": [
                        {
                            "role": "hook",
                            "start_seconds": 0,
                            "end_seconds": 10,
                            "function_text": "grab",
                            "devices": ["contradiction"],
                            "evidence_quote": "hello world",
                            "evidence_start": 0,
                            "evidence_end": 3,
                        },
                        {
                            "role": "close",
                            "start_seconds": 80,
                            "end_seconds": 100,
                            "function_text": "wrap",
                            "devices": [],
                            "evidence_quote": "that is why",
                            "evidence_start": 80,
                            "evidence_end": 82,
                        },
                    ],
                }
            ),
            {"input_tokens": 100, "output_tokens": 50},
        )


def _wipe(session):
    session.execute(
        text(
            "DELETE FROM content_structure_sections WHERE run_id IN "
            "(SELECT id FROM content_analysis_runs WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%'))"
        )
    )
    session.execute(
        text(
            "DELETE FROM content_structure_summaries WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%')"
        )
    )
    session.execute(
        text(
            "DELETE FROM content_analysis_chunks WHERE run_id IN "
            "(SELECT id FROM content_analysis_runs WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%'))"
        )
    )
    session.execute(text("DELETE FROM api_raw_responses WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFS%')"))
    session.execute(text("DELETE FROM provider_runs WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFS%')"))
    session.execute(text("DELETE FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%')"))
    session.execute(
        text(
            "DELETE FROM transcript_segments WHERE transcript_id IN "
            "(SELECT id FROM transcripts WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%'))"
        )
    )
    session.execute(text("DELETE FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%')"))
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFS%')"))
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidFS%'"))
    session.execute(
        text("UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"),
        {"cid": YT},
    )
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidFS%'"))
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
    _wipe(session)
    yield session
    session.rollback()
    _wipe(session)
    session.close()
    engine.dispose()


def _setup(db):
    settings = get_settings()
    collected = datetime(2026, 9, 5, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Framework Structure Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 100,
        },
        collected_at=collected,
        workspace_id=LEGACY_WORKSPACE_ID,
    )
    video = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": "vidFS00000001",
            "title": "Every Level of Wealth",
            "published_at": collected,
            "duration_seconds": 120,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 5,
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
        full_text=" ".join(["word"] * 400),
        word_count=400,
        segment_count=20,
        quality_status="excellent",
        retrieved_at=now_utc(),
    )
    db.add(t)
    db.flush()
    for i in range(20):
        db.add(
            TranscriptSegment(
                id=new_id(),
                transcript_id=t.id,
                segment_index=i,
                start_seconds=float(i * 5),
                end_seconds=float(i * 5 + 4),
                duration_seconds=4.0,
                text=" ".join(["word"] * 40),
            )
        )
    db.commit()
    return channel, video, t


def test_extract_then_skip(db):
    channel, video, _t = _setup(db)
    assert len(list_eligible_videos(db, channel.id)) == 1
    jobs = enqueue_for_videos(db, channel.id, [video.id], force=True)
    assert len(jobs) == 1
    analyze_one(db, jobs[0], client=FakeClaude())
    db.refresh(jobs[0])
    assert jobs[0].status == "completed"
    assert db.query(ContentStructureSummary).filter_by(video_id=video.id).count() == 1
    assert db.query(ContentStructureSection).count() >= 1
    run = db.query(ContentAnalysisRun).filter_by(video_id=video.id).one()
    assert run.prompt_version == "framework_extractor_v1"
    assert run.cost_usd and run.cost_usd > 0
    cov = coverage_for_channel(db, channel.id)
    assert cov["analyzed"] == 1
    assert cov["chunks_ready"] == 0
    assert cov["total_cost_usd"] and cov["total_cost_usd"] > 0
    assert abs(cov["total_cost_usd"] - float(run.cost_usd)) < 1e-9
    again = enqueue_for_videos(db, channel.id, [video.id], force=False)
    assert again == []


def _channel_on_workspace(db, *, workspace_id: str, title: str):
    settings = get_settings()
    collected = datetime(2026, 9, 5, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": title,
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 100,
        },
        collected_at=collected,
        workspace_id=workspace_id,
    )
    video = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": "vidFS00000001",
            "title": "Every Level of Wealth",
            "published_at": collected,
            "duration_seconds": 120,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 5,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    return channel, video, collected


def _transcript(db, video):
    t = Transcript(
        id=new_id(),
        video_id=video.id,
        provider="test",
        status="complete",
        full_text=" ".join(["word"] * 400),
        word_count=400,
        segment_count=20,
        quality_status="excellent",
        retrieved_at=now_utc(),
    )
    db.add(t)
    db.flush()
    for i in range(20):
        db.add(
            TranscriptSegment(
                id=new_id(),
                transcript_id=t.id,
                segment_index=i,
                start_seconds=float(i * 5),
                end_seconds=float(i * 5 + 4),
                duration_seconds=4.0,
                text=" ".join(["word"] * 40),
            )
        )
    db.commit()
    return t


def test_analyze_one_succeeds_when_same_youtube_id_exists_on_two_channels(db):
    other = Workspace(id=str(uuid4()), name="Other workspace")
    db.add(other)
    db.flush()
    channel_a, video_a, _ = _channel_on_workspace(db, workspace_id=LEGACY_WORKSPACE_ID, title="A")
    _channel_on_workspace(db, workspace_id=other.id, title="B")
    _transcript(db, video_a)

    jobs = enqueue_for_videos(db, channel_a.id, [video_a.id], force=True)
    assert len(jobs) == 1
    analyze_one(db, jobs[0], client=FakeClaude())
    db.refresh(jobs[0])
    assert jobs[0].status == "completed"


def test_analyze_one_marks_failed_when_extract_errors_with_shared_youtube_id(db):
    other = Workspace(id=str(uuid4()), name="Other workspace")
    db.add(other)
    db.flush()
    channel_a, video_a, _ = _channel_on_workspace(db, workspace_id=LEGACY_WORKSPACE_ID, title="A")
    _channel_on_workspace(db, workspace_id=other.id, title="B")
    _transcript(db, video_a)

    class Boom:
        def complete_json(self, *, system, user, model):
            raise RuntimeError("claude down")

    jobs = enqueue_for_videos(db, channel_a.id, [video_a.id], force=True)
    analyze_one(db, jobs[0], client=Boom())
    db.refresh(jobs[0])
    assert jobs[0].status == "failed"
    assert "claude down" in (jobs[0].error or "")
