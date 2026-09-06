from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.comments.demand_pipeline import cluster_one, enqueue_demand_job
from app.config import get_settings
from app.ingestion.persist import new_id, now_utc, upsert_channel, upsert_video
from app.models import Comment, CommentClassification, CommentCollection
from app.models.demand import CommentCluster, CommentClusterMember, CommentEmbedding


pytestmark = pytest.mark.integration


class FakeVoyage:
    def embed(self, texts: list[str], *, model: str):
        vecs = []
        for text in texts:
            lower = text.lower()
            if "funeral" in lower or "private equity" in lower or "pe " in lower:
                vecs.append([1.0, 0.0, 0.0])
            elif "bot" in lower:
                vecs.append([0.0, 1.0, 0.0])
            else:
                vecs.append([0.0, 0.0, 1.0])
        return vecs, len(texts)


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
    cid = "UCdemandtest000000001"
    session.rollback()
    session.execute(
        text(
            "DELETE FROM comment_cluster_members WHERE cluster_id IN "
            "(SELECT id FROM comment_clusters WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid))"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM comment_clusters WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": cid},
    )
    session.execute(
        text(
            "DELETE FROM comment_embeddings WHERE channel_id IN "
            "(SELECT id FROM channels WHERE youtube_channel_id = :cid)"
        ),
        {"cid": cid},
    )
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
    session.execute(text("DELETE FROM ingestion_jobs WHERE input_ref = :cid"), {"cid": cid})
    session.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": cid})
    session.commit()
    session.close()
    engine.dispose()


def _comment(video_id, youtube_id, text, likes=1, author=None):
    return Comment(
        id=new_id(),
        youtube_comment_id=youtube_id,
        video_id=video_id,
        author_display_name=author,
        text_raw=text,
        like_count=likes,
        is_reply=False,
        collected_at=now_utc(),
        source="youtube.data_api.v3",
    )


def _class(comment, labels, topic=None, question=None):
    return CommentClassification(
        id=new_id(),
        comment_id=comment.id,
        video_id=comment.video_id,
        labels=labels,
        topic=topic,
        question=question,
        content_hash="x",
        prompt_version="classify_v1",
        model="claude-haiku-4-5",
        classified_at=now_utc(),
    )


def test_demand_clusters_same_ask_across_videos_and_skips_none(db):
    settings = get_settings()
    collected = datetime(2026, 9, 2, tzinfo=timezone.utc)
    channel = upsert_channel(
        db,
        {
            "youtube_channel_id": "UCdemandtest000000001",
            "title": "Demand Fixture",
            "subscriber_count": 10,
            "hidden_subscriber_count": False,
            "video_count": 2,
            "view_count": 100,
        },
        collected_at=collected,
    )
    v1 = upsert_video(
        db, channel,
        {"youtube_video_id": "vidDEM0001", "title": "One", "published_at": collected, "duration_seconds": 1200, "view_count": 1000, "like_count": 10, "comment_count": 3, "privacy_status": "public"},
        collected_at=collected, settings=settings,
    )
    v2 = upsert_video(
        db, channel,
        {"youtube_video_id": "vidDEM0002", "title": "Two", "published_at": collected, "duration_seconds": 1100, "view_count": 800, "like_count": 8, "comment_count": 2, "privacy_status": "public"},
        collected_at=collected, settings=settings,
    )
    a = _comment(v1.id, "UgA", "Please cover private equity buying funeral homes", 20, author="alice")
    b = _comment(v2.id, "UgB", "Could you do PE funeral companies next?", 8, author="bob")
    c = _comment(v1.id, "UgC", "YouTube is full of bot comments, expose that", 5, author="cara")
    d = _comment(v1.id, "UgD", "nice video thanks", 1, author="dan")
    cadence = _comment(v1.id, "UgE", "Bro upload a new video", 19, author="ed")
    n1 = _comment(v1.id, "UgN1", "please create a video on nvidia", 0, author="spam")
    n2 = _comment(v1.id, "UgN2", "please create a video on nvidia", 0, author="spam")
    n3 = _comment(v1.id, "UgN3", "please create a video on nvidia", 0, author="spam")
    db.add_all([a, b, c, d, cadence, n1, n2, n3])
    db.add_all(
        [
            _class(a, ["topic_request"], topic="PE funeral homes"),
            _class(b, ["topic_request"], topic="PE buying funeral companies"),
            _class(c, ["topic_request"], topic="YouTube bot comments"),
            _class(d, []),
            _class(cadence, ["topic_request"], topic="new video"),
            _class(n1, ["topic_request"], topic="nvidia"),
            _class(n2, ["topic_request"], topic="nvidia"),
            _class(n3, ["topic_request"], topic="nvidia"),
        ]
    )
    db.add_all(
        [
            CommentCollection(id=new_id(), video_id=v1.id, status="collected", policy="all", top_level_count=3, reply_count=0, collected_at=now_utc()),
            CommentCollection(id=new_id(), video_id=v2.id, status="collected", policy="all", top_level_count=1, reply_count=0, collected_at=now_utc()),
        ]
    )
    db.commit()

    job = enqueue_demand_job(db, channel.id)
    assert job is not None
    cluster_one(db, job, client=FakeVoyage())
    db.refresh(job)
    assert job.status == "completed"
    assert db.query(CommentEmbedding).filter_by(channel_id=channel.id).count() == 7
    requests = db.query(CommentCluster).filter_by(channel_id=channel.id, family="request").all()
    titles = [r.title.lower() for r in requests]
    assert not any("new video" in t for t in titles)
    funeral = [r for r in requests if "funeral" in r.title.lower() or "pe" in r.title.lower()]
    assert funeral
    assert funeral[0].video_count == 2
    assert funeral[0].comment_count == 2
    nvidia = [r for r in requests if "nvidia" in r.title.lower()]
    assert nvidia
    assert nvidia[0].comment_count == 1
    assert db.query(CommentClusterMember).filter_by(cluster_id=funeral[0].id).count() == 2

    again = enqueue_demand_job(db, channel.id)
    cluster_one(db, again, client=FakeVoyage())
    db.refresh(again)
    assert again.item_count == 0
    assert db.query(CommentEmbedding).filter_by(channel_id=channel.id).count() == 7
