from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.ingestion.persist import upsert_channel, upsert_video
from app.models import Comment, CommentCollection
from app.models.workspace import LEGACY_WORKSPACE_ID
from app.comments.pipeline import enqueue_for_channel, fetch_one, refresh_video_stats
from app.services.youtube.client import YouTubeAPIError


pytestmark = pytest.mark.integration


def _thread(cid: str, text: str, likes: int = 1, replies: list | None = None, total_replies: int = 0):
    return {
        "id": f"t-{cid}",
        "snippet": {
            "videoId": "vidCMMT0001",
            "totalReplyCount": total_replies,
            "topLevelComment": {
                "id": cid,
                "snippet": {
                    "authorDisplayName": "Viewer",
                    "authorChannelId": {"value": "UCview"},
                    "textDisplay": text,
                    "likeCount": likes,
                    "publishedAt": "2026-04-01T00:00:00Z",
                    "updatedAt": "2026-04-01T00:00:00Z",
                },
            },
        },
        "replies": {"comments": replies or []},
    }


class FakeYouTube:
    def __init__(
        self,
        *,
        threads=None,
        extra_replies=None,
        fail_reason: str | None = None,
        live_comment_count: int = 1945,
    ) -> None:
        self.threads = threads or []
        self.extra_replies = extra_replies or []
        self.fail_reason = fail_reason
        self.live_comment_count = live_comment_count
        self.calls: list[dict] = []
        self.thread_orders: list[str] = []

    def videos_list(self, **params):
        self.calls.append({"endpoint": "videos.list", "quota_units": 1, "status_code": 200, "ok": True})
        ids = [vid for vid in (params.get("id") or "").split(",") if vid]
        return {
            "items": [
                {
                    "id": vid,
                    "snippet": {
                        "title": "Long one",
                        "channelId": "UCcommenttest000000001",
                        "publishedAt": "2026-09-01T00:00:00Z",
                    },
                    "statistics": {
                        "viewCount": "1000",
                        "likeCount": "10",
                        "commentCount": str(self.live_comment_count),
                    },
                    "contentDetails": {"duration": "PT20M"},
                    "status": {"privacyStatus": "public"},
                    "topicDetails": {},
                }
                for vid in ids
            ]
        }

    def comment_threads_list(self, **params):
        if self.fail_reason:
            self.calls.append({"endpoint": "commentThreads.list", "quota_units": 1, "status_code": 403, "ok": False})
            raise YouTubeAPIError("comments disabled", status_code=403, reason=self.fail_reason)
        self.calls.append({"endpoint": "commentThreads.list", "quota_units": 1, "status_code": 200, "ok": True})
        self.thread_orders.append(params.get("order"))
        return {"items": list(self.threads)}

    def comments_list(self, **params):
        self.calls.append({"endpoint": "comments.list", "quota_units": 1, "status_code": 200, "ok": True})
        return {"items": list(self.extra_replies)}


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
    cid = "UCcommenttest000000001"
    session.rollback()
    session.execute(text("DELETE FROM comments WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM comment_collections WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM api_raw_responses WHERE item_id LIKE 'vidCMMT%' OR item_id LIKE 'Ug%'"), {"cid": cid})
    session.execute(text("DELETE FROM api_usage WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM video_snapshots WHERE video_id IN (SELECT id FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
    session.execute(text("DELETE FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("DELETE FROM channel_baselines WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("DELETE FROM channel_snapshots WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("UPDATE ingestion_jobs SET channel_id = NULL WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref LIKE 'vidCMMT%'"))
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": cid})
    session.commit()
    session.close()
    engine.dispose()


def _channel(db):
    settings = get_settings()
    collected = datetime(2026, 9, 1, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": "UCcommenttest000000001",
            "title": "Comment Fixture",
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
            "youtube_video_id": "vidCMMT0001",
            "title": "Long one",
            "published_at": collected,
            "duration_seconds": 1200,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 3,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    db.commit()
    return channel, video


def test_missing_batch_picks_newest_published(db):
    channel, older = _channel(db)
    settings = get_settings()
    newer = upsert_video(
        db,
        channel,
        {
            "youtube_video_id": "vidCMMT0002",
            "title": "Newer missing",
            "published_at": datetime(2026, 9, 2, tzinfo=timezone.utc),
            "duration_seconds": 1200,
            "view_count": 1000,
            "like_count": 10,
            "comment_count": 5,
            "privacy_status": "public",
        },
        collected_at=datetime(2026, 9, 2, tzinfo=timezone.utc),
        settings=settings,
    )
    db.commit()
    jobs = enqueue_for_channel(db, channel.id, target="missing", policy="all", limit=1)
    assert len(jobs) == 1
    assert jobs[0].input_ref == newer.youtube_video_id


def test_fetch_stores_raw_and_does_not_duplicate(db):
    channel, video = _channel(db)
    reply = {
        "id": "Ugreply1",
        "snippet": {
            "parentId": "Ugtop1",
            "authorDisplayName": "Sam",
            "textDisplay": "Also hospitals",
            "likeCount": 2,
            "publishedAt": "2026-04-01T01:00:00Z",
            "updatedAt": "2026-04-01T01:00:00Z",
        },
    }
    extra = {
        "id": "Ugreply2",
        "snippet": {
            "parentId": "Ugtop1",
            "authorDisplayName": "Pat",
            "textDisplay": "And Dollar General",
            "likeCount": 1,
            "publishedAt": "2026-04-01T02:00:00Z",
            "updatedAt": "2026-04-01T02:00:00Z",
        },
    }
    fake = FakeYouTube(
        threads=[_thread("Ugtop1", "Please cover PE vet clinics", likes=9, replies=[reply], total_replies=2)],
        extra_replies=[reply, extra],
    )
    jobs = enqueue_for_channel(db, channel.id, target="missing", policy="top_100")
    assert len(jobs) == 1
    fetch_one(db, jobs[0], client=fake)
    db.refresh(jobs[0])
    assert jobs[0].status == "completed"
    rows = db.query(Comment).filter_by(video_id=video.id).all()
    assert {c.youtube_comment_id for c in rows} == {"Ugtop1", "Ugreply1", "Ugreply2"}
    top = next(c for c in rows if not c.is_reply)
    assert top.text_raw == "Please cover PE vet clinics"
    assert fake.thread_orders == ["relevance", "time"]
    coll = db.query(CommentCollection).filter_by(video_id=video.id).one()
    assert coll.status == "collected"
    assert coll.top_level_count == 1
    assert coll.reply_count == 2

    again = enqueue_for_channel(db, channel.id, target="missing", policy="top_100")
    assert again == []
    db.refresh(video)
    assert video.comment_count == 1945
    assert coll.youtube_comment_count == 1945


def test_all_policy_walks_newest_once(db):
    channel, video = _channel(db)
    fake = FakeYouTube(threads=[_thread("Ugtop1", "Please cover PE vet clinics", likes=9)])
    jobs = enqueue_for_channel(db, channel.id, target="missing", policy="all")
    assert len(jobs) == 1
    fetch_one(db, jobs[0], client=fake)
    db.refresh(jobs[0])
    assert jobs[0].status == "completed"
    assert fake.thread_orders == ["time"]
    coll = db.query(CommentCollection).filter_by(video_id=video.id).one()
    assert coll.policy == "all"
    assert coll.orders == ["time"]


def test_refresh_video_stats_updates_stale_comment_count(db):
    channel, video = _channel(db)
    assert video.comment_count == 3
    fake = FakeYouTube(live_comment_count=1945)
    updated = refresh_video_stats(db, [video], client=fake)
    db.refresh(video)
    assert updated == 1
    assert video.comment_count == 1945
    assert video.stats_collected_at is not None
    assert not any(c["endpoint"].startswith("commentThreads") for c in fake.calls)


def test_comments_disabled_is_explicit(db):
    channel, video = _channel(db)
    jobs = enqueue_for_channel(db, channel.id, target="missing", policy="top_100")
    fake = FakeYouTube(fail_reason="commentsDisabled")
    fetch_one(db, jobs[0], client=fake)
    db.refresh(jobs[0])
    assert jobs[0].status == "unavailable"
    coll = db.query(CommentCollection).filter_by(video_id=video.id).one()
    assert coll.status == "comments_disabled"
    assert db.query(Comment).filter_by(video_id=video.id).count() == 0
