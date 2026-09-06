from __future__ import annotations

from app.config import get_settings
from app.ingestion.pipeline import ingest_channel
from app.ingestion.persist import new_id
from app.models import ApiUsage, IngestionJob, Video, VideoPerformanceMetric


class FakeYouTube:
    calls: list[dict]

    def __init__(self) -> None:
        self.calls = []

    def close(self) -> None:
        pass

    def channels_list(self, **params):
        self.calls.append({"endpoint": "channels.list", "quota_units": 1, "status_code": 200, "ok": True})
        return {
            "items": [
                {
                    "id": "UCfakechannel000000000001",
                    "snippet": {
                        "title": "Fake Finance",
                        "description": "A test channel",
                        "publishedAt": "2019-01-01T00:00:00Z",
                        "customUrl": "@fakefinance",
                        "thumbnails": {"high": {"url": "https://example.com/c.jpg"}},
                    },
                    "statistics": {
                        "viewCount": "5000000",
                        "subscriberCount": "800000",
                        "hiddenSubscriberCount": False,
                        "videoCount": "3",
                    },
                    "contentDetails": {"relatedPlaylists": {"uploads": "UUfakeuploads00000000001"}},
                }
            ]
        }

    def playlist_items_list(self, **params):
        self.calls.append({"endpoint": "playlistItems.list", "quota_units": 1, "status_code": 200, "ok": True})
        return {
            "items": [
                {"contentDetails": {"videoId": "vidAAAAAAAAA"}, "status": {"privacyStatus": "public"}},
                {"contentDetails": {"videoId": "vidBBBBBBBBB"}, "status": {"privacyStatus": "public"}},
                {"contentDetails": {"videoId": "vidCCCCCCCCC"}, "status": {"privacyStatus": "public"}},
                {"contentDetails": {"videoId": "vidDELETEDXX"}, "status": {"privacyStatus": "public"}},
            ]
        }

    def videos_list(self, **params):
        self.calls.append({"endpoint": "videos.list", "quota_units": 1, "status_code": 200, "ok": True})
        return {
            "items": [
                _video("vidAAAAAAAAA", "How X Makes Money", "PT18M", 100_000, "2024-01-01T00:00:00Z"),
                _video("vidBBBBBBBBB", "The Collapse of Y", "PT20M", 100_000, "2024-06-01T00:00:00Z"),
                _video("vidCCCCCCCCC", "The $4 Billion Secret", "PT22M", 400_000, "2025-01-01T00:00:00Z"),
            ]
        }


def _video(vid: str, title: str, duration: str, views: int, published: str) -> dict:
    return {
        "id": vid,
        "snippet": {
            "title": title,
            "channelId": "UCfakechannel000000000001",
            "publishedAt": published,
            "thumbnails": {"high": {"url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}},
            "categoryId": "27",
            "tags": ["finance"],
        },
        "contentDetails": {"duration": duration},
        "statistics": {"viewCount": str(views), "likeCount": "100", "commentCount": "20"},
        "status": {"privacyStatus": "public", "embeddable": True},
        "topicDetails": {"topicCategories": ["https://en.wikipedia.org/wiki/Finance"]},
    }


def test_ingest_enumerates_playlist_not_search_and_scores_outliers():
    import pytest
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
    db = Session()
    fake_channel_id = "UCfakechannel000000000001"
    try:
        job = IngestionJob(
            id=new_id(),
            job_type="ingest_channel",
            status="pending",
            input_ref="@fakefinance",
            provider="youtube",
        )
        db.add(job)
        db.commit()

        fake = FakeYouTube()
        ingest_channel(db, job, client=fake)  # type: ignore[arg-type]

        db.refresh(job)
        assert job.status == "partially_completed"
        assert job.item_count == 3
        assert job.skipped_count == 1
        endpoints = [row.endpoint for row in db.query(ApiUsage).filter_by(ingestion_job_id=job.id).all()]
        assert "playlistItems.list" in endpoints
        assert "search.list" not in endpoints

        from app.models import Channel

        channel = db.query(Channel).filter_by(youtube_channel_id=fake_channel_id).one()
        videos = db.query(Video).filter_by(channel_id=channel.id).all()
        assert {v.youtube_video_id for v in videos} == {"vidAAAAAAAAA", "vidBBBBBBBBB", "vidCCCCCCCCC"}

        star = db.query(Video).filter_by(youtube_video_id="vidCCCCCCCCC").one()
        perf = (
            db.query(VideoPerformanceMetric)
            .filter_by(video_id=star.id, reference_group="all_longform")
            .one()
        )
        assert perf.relative_performance == 4.0
        assert perf.performance_bucket == "breakout"
    finally:
        db.rollback()
        db.execute(text("""
            DELETE FROM transcript_segments
             WHERE transcript_id IN (
               SELECT t.id FROM transcripts t
               JOIN videos v ON v.id = t.video_id
               JOIN channels c ON c.id = v.channel_id
              WHERE c.youtube_channel_id = :cid)
        """), {"cid": fake_channel_id})
        db.execute(text("""
            DELETE FROM transcripts
             WHERE video_id IN (SELECT v.id FROM videos v
               JOIN channels c ON c.id = v.channel_id
              WHERE c.youtube_channel_id = :cid)
        """), {"cid": fake_channel_id})
        db.execute(text("""
            DELETE FROM provider_runs
             WHERE ingestion_job_id IN (
               SELECT id FROM ingestion_jobs
                WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)
                   OR input_ref = '@fakefinance')
        """), {"cid": fake_channel_id})
        db.execute(text("""
            DELETE FROM video_performance_metrics
             WHERE video_id IN (SELECT v.id FROM videos v
               JOIN channels c ON c.id = v.channel_id
              WHERE c.youtube_channel_id = :cid)
        """), {"cid": fake_channel_id})
        db.execute(text("""
            DELETE FROM video_snapshots
             WHERE video_id IN (SELECT v.id FROM videos v
               JOIN channels c ON c.id = v.channel_id
              WHERE c.youtube_channel_id = :cid)
        """), {"cid": fake_channel_id})
        db.execute(text("""
            DELETE FROM videos WHERE channel_id IN (
              SELECT id FROM channels WHERE youtube_channel_id = :cid)
        """), {"cid": fake_channel_id})
        db.execute(text("DELETE FROM channel_baselines WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": fake_channel_id})
        db.execute(text("DELETE FROM channel_snapshots WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": fake_channel_id})
        db.execute(text("DELETE FROM api_raw_responses WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref = '@fakefinance' OR channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": fake_channel_id})
        db.execute(text("DELETE FROM api_usage WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref = '@fakefinance' OR channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": fake_channel_id})
        db.execute(text("DELETE FROM ingestion_jobs WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid) OR input_ref = '@fakefinance'"), {"cid": fake_channel_id})
        db.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": fake_channel_id})
        db.commit()
        db.close()
        engine.dispose()
