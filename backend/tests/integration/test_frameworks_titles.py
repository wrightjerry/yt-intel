from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.content.pipeline import analyze_one, enqueue_for_videos
from app.content.title_formulas import FORMULA_VERSION
from app.content.titles_board import build_titles_board
from app.ingestion.persist import new_id, now_utc, upsert_channel, upsert_video
from app.models import Transcript, TranscriptSegment, VideoPerformanceMetric


pytestmark = pytest.mark.integration

YT = "UCfwtitles0000000001"


class FakeClaude:
    def complete_json(self, *, system, user, model):
        import json

        return (
            json.dumps(
                {
                    "archetype": "ladder",
                    "archetype_rationale": "levels",
                    "sections": [
                        {
                            "role": "hook",
                            "start_seconds": 0,
                            "end_seconds": 12,
                            "function_text": "grab",
                            "devices": ["pov_scenario"],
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
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%'))"
        )
    )
    session.execute(
        text(
            "DELETE FROM content_structure_summaries WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%')"
        )
    )
    session.execute(
        text(
            "DELETE FROM content_analysis_chunks WHERE run_id IN "
            "(SELECT id FROM content_analysis_runs WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%'))"
        )
    )
    session.execute(
        text(
            "DELETE FROM api_raw_responses WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFT%')"
        )
    )
    session.execute(
        text(
            "DELETE FROM provider_runs WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidFT%')"
        )
    )
    session.execute(
        text("DELETE FROM content_analysis_runs WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%')")
    )
    session.execute(
        text(
            "DELETE FROM transcript_segments WHERE transcript_id IN "
            "(SELECT id FROM transcripts WHERE video_id IN "
            "(SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%'))"
        )
    )
    session.execute(text("DELETE FROM transcripts WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%')"))
    session.execute(
        text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE youtube_video_id LIKE 'vidFT%')")
    )
    session.execute(text("DELETE FROM videos WHERE youtube_video_id LIKE 'vidFT%'"))
    session.execute(
        text(
            "UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": YT},
    )
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidFT%'"))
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


def _video(db, channel, yt_id: str, title: str, bucket: str, rel: float):
    settings = get_settings()
    collected = datetime(2026, 9, 5, tzinfo=timezone.utc)
    video = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": yt_id,
            "title": title,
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
    db.add(
        VideoPerformanceMetric(
            id=new_id(),
            video_id=video.id,
            reference_group="all_longform",
            relative_performance=rel,
            performance_bucket=bucket,
            calculation_version=settings.calculation_version,
            calculated_at=now_utc(),
        )
    )
    db.commit()
    return video


def test_build_titles_board_and_endpoint(db):
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app

    collected = datetime(2026, 9, 5, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": YT,
            "title": "Framework Titles Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 3,
            "view_count": 100,
        },
        collected_at=collected,
    )
    v_break = _video(db, channel, "vidFT00000001", "Every Level of Wealth", "breakout", 3.0)
    v_norm = _video(db, channel, "vidFT00000002", "Banking Basics", "normal", 1.0)
    v_under = _video(db, channel, "vidFT00000003", "I Regret This Stock", "severe_underperformer", 0.2)

    for v in (v_break, v_norm, v_under):
        jobs = enqueue_for_videos(db, channel.id, [v.id], force=True)
        assert len(jobs) == 1
        analyze_one(db, jobs[0], client=FakeClaude())

    board = build_titles_board(db, channel.id)
    assert board["formula_version"] == FORMULA_VERSION
    assert board["cohorts"]["breakout"]["n"] == 1
    assert board["cohorts"]["normal"]["n"] == 1
    assert board["cohorts"]["under"]["n"] == 1
    assert board["cohorts"]["breakout"]["top_formula"] == "every_level"
    assert board["cohorts"]["breakout"]["videos"][0]["alignment"] == "aligned"
    assert board["cohorts"]["normal"]["top_formula"] == "other"
    assert board["cohorts"]["under"]["top_formula"] == "pov_i"
    # FakeClaude always returns ladder → pov_i is mismatch
    assert board["cohorts"]["under"]["videos"][0]["alignment"] == "mismatch"

    def _override():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override
    try:
        client = TestClient(app)
        r = client.get(f"/api/channels/{channel.id}/frameworks/titles")
        assert r.status_code == 200
        body = r.json()
        assert body["formula_version"] == FORMULA_VERSION
        assert sum(body["cohorts"][k]["n"] for k in ("breakout", "normal", "under")) == 3
        assert body["cohorts"]["breakout"]["top_formula"] == "every_level"
    finally:
        app.dependency_overrides.pop(get_db, None)
