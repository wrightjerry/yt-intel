from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.comments.classify import PROMPT_VERSION, content_hash
from app.comments.classify_pipeline import classify_one, enqueue_classify_for_videos
from app.config import get_settings
from app.ingestion.persist import new_id, now_utc, upsert_channel, upsert_video
from app.models import Comment, CommentClassification, CommentCollection


pytestmark = pytest.mark.integration


class FakeClaude:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def complete_json(self, *, system: str, user: str, model: str):
        self.calls.append({"system": system, "user": user, "model": model})
        ids = []
        for line in user.splitlines():
            if line.startswith("- id="):
                ids.append(line.split("id=", 1)[1].split()[0])
        payload = {
            "results": [
                {
                    "id": cid,
                    "labels": ["topic_request", "question"],
                    "topic": "private credit",
                    "question": "What happens to deposits?",
                    "missing_info": None,
                }
                for cid in ids
            ]
        }
        return json.dumps(payload), {"input_tokens": 20, "output_tokens": 10}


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
    cid = "UCclassifytest00000001"
    session.rollback()
    session.execute(
        text(
            "DELETE FROM comment_classifications WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM comments WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM comment_collections WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM provider_runs WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidCLSF%' OR channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(text("DELETE FROM api_raw_responses WHERE item_id LIKE 'vidCLSF%'"))
    session.execute(
        text(
            "DELETE FROM api_raw_responses WHERE ingestion_job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE input_ref LIKE 'vidCLSF%' OR channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM video_performance_metrics WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM video_snapshots WHERE video_id IN "
            "(SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM channel_baselines WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM channel_snapshots WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": cid},
    )
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidCLSF%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": cid})
    session.commit()
    session.close()
    engine.dispose()


def _setup(db):
    settings = get_settings()
    collected = datetime(2026, 9, 2, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": "UCclassifytest00000001",
            "title": "Classify Fixture",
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
            "youtube_video_id": "vidCLSF0001",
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
    keep = Comment(
        id=new_id(),
        youtube_comment_id="UgKeep1",
        video_id=video.id,
        text_raw="Please cover private credit and what happens to retail deposits next.",
        like_count=12,
        is_reply=False,
        collected_at=now_utc(),
        source="youtube.data_api.v3",
    )
    skip = Comment(
        id=new_id(),
        youtube_comment_id="UgSkip1",
        video_id=video.id,
        text_raw="first",
        like_count=0,
        is_reply=False,
        collected_at=now_utc(),
        source="youtube.data_api.v3",
    )
    db.add_all([keep, skip])
    db.add(
        CommentCollection(
            id=new_id(),
            video_id=video.id,
            status="collected",
            policy="all",
            top_level_count=2,
            reply_count=0,
            collected_at=now_utc(),
        )
    )
    db.commit()
    return channel, video, keep, skip


def test_classify_stores_labels_and_skips_unchanged(db):
    channel, video, keep, skip = _setup(db)
    original = keep.text_raw
    jobs = enqueue_classify_for_videos(db, channel.id, [video.id])
    assert len(jobs) == 1
    fake = FakeClaude()
    classify_one(db, jobs[0], client=fake)
    db.refresh(jobs[0])
    assert jobs[0].status == "completed"
    assert jobs[0].item_count == 2
    assert len(fake.calls) == 1
    row = db.query(CommentClassification).filter_by(comment_id=keep.id).one()
    assert row.labels == ["topic_request", "question"]
    assert row.topic == "private credit"
    assert row.prompt_version == PROMPT_VERSION
    db.refresh(keep)
    assert keep.text_raw == original
    assert row.content_hash == content_hash(original, PROMPT_VERSION)
    assert db.query(CommentClassification).filter_by(comment_id=skip.id).one()

    again = enqueue_classify_for_videos(db, channel.id, [video.id])
    assert again == []
    forced = enqueue_classify_for_videos(db, channel.id, [video.id], force=True)
    assert len(forced) == 1
    classify_one(db, forced[0], client=fake)
    db.refresh(forced[0])
    assert forced[0].status == "completed"
    assert len(fake.calls) == 2
    assert db.query(CommentClassification).filter_by(video_id=video.id).count() == 2


def test_classify_commits_after_each_batch(db, monkeypatch):
    channel, video, keep, skip = _setup(db)
    keep2 = Comment(
        id=new_id(),
        youtube_comment_id="UgKeep2",
        video_id=video.id,
        text_raw="Please also cover treasury yields and duration risk for retail investors.",
        like_count=4,
        is_reply=False,
        collected_at=now_utc(),
        source="youtube.data_api.v3",
    )
    db.add(keep2)
    db.commit()
    monkeypatch.setattr(
        "app.comments.classify_pipeline.chunks",
        lambda items, size=1: [[item] for item in items],
    )
    bind = db.get_bind()
    seen: list[int] = []

    class SpyClaude(FakeClaude):
        def complete_json(self, *, system: str, user: str, model: str):
            if self.calls:
                from sqlalchemy.orm import sessionmaker

                other = sessionmaker(bind=bind)()
                seen.append(other.query(CommentClassification).filter_by(video_id=video.id).count())
                other.close()
            return super().complete_json(system=system, user=user, model=model)

    jobs = enqueue_classify_for_videos(db, channel.id, [video.id])
    classify_one(db, jobs[0], client=SpyClaude())
    db.refresh(jobs[0])
    assert seen == [1, 2]
    assert jobs[0].status == "completed"
    assert jobs[0].item_count == 3
    assert (jobs[0].progress or {}).get("to_classify") == 3
