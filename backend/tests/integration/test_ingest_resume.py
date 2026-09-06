from __future__ import annotations

from app.config import get_settings
from app.ingestion.pipeline import ingest_channel
from app.ingestion.persist import new_id
from app.models import IngestionJob
from app.services.youtube.client import YouTubeAPIError


class PagingFake:
    def __init__(self, fail_on_token: str | None = None) -> None:
        self.calls: list[dict] = []
        self.playlist_tokens: list[str | None] = []
        self.fail_on_token = fail_on_token
        self.channel_list_calls = 0

    def close(self) -> None:
        pass

    def channels_list(self, **params):
        self.channel_list_calls += 1
        self.calls.append({"endpoint": "channels.list", "quota_units": 1, "status_code": 200, "ok": True})
        return {
            "items": [
                {
                    "id": "UCfakechannel000000000002",
                    "snippet": {"title": "Resume Channel", "publishedAt": "2019-01-01T00:00:00Z"},
                    "statistics": {
                        "viewCount": "100",
                        "subscriberCount": "10",
                        "hiddenSubscriberCount": False,
                        "videoCount": "4",
                    },
                    "contentDetails": {"relatedPlaylists": {"uploads": "UUfakeuploads00000000002"}},
                }
            ]
        }

    def playlist_items_list(self, **params):
        token = params.get("pageToken")
        self.playlist_tokens.append(token)
        if self.fail_on_token is not None and token == self.fail_on_token:
            raise YouTubeAPIError("simulated page fail", status_code=500)
        self.calls.append({"endpoint": "playlistItems.list", "quota_units": 1, "status_code": 200, "ok": True})
        if not token:
            return {
                "nextPageToken": "PAGE2",
                "items": [
                    {"contentDetails": {"videoId": "vidRESUME0001"}},
                    {"contentDetails": {"videoId": "vidRESUME0002"}},
                ],
            }
        return {
            "items": [
                {"contentDetails": {"videoId": "vidRESUME0003"}},
                {"contentDetails": {"videoId": "vidRESUME0004"}},
            ]
        }

    def videos_list(self, **params):
        self.calls.append({"endpoint": "videos.list", "quota_units": 1, "status_code": 200, "ok": True})
        ids = [i for i in (params.get("id") or "").split(",") if i]
        return {
            "items": [
                {
                    "id": vid,
                    "snippet": {
                        "title": vid,
                        "channelId": "UCfakechannel000000000002",
                        "publishedAt": "2024-01-01T00:00:00Z",
                    },
                    "contentDetails": {"duration": "PT10M"},
                    "statistics": {"viewCount": "100", "likeCount": "1", "commentCount": "0"},
                    "status": {"privacyStatus": "public"},
                }
                for vid in ids
            ]
        }


def test_playlist_enumeration_resumes_from_page_token():
    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app.models import Base, Video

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
    cid = "UCfakechannel000000000002"
    try:
        job = IngestionJob(
            id=new_id(),
            job_type="ingest_channel",
            status="pending",
            input_ref="@fakeresume",
            provider="youtube",
            progress={"stage": "queued"},
        )
        db.add(job)
        db.commit()

        first = PagingFake(fail_on_token="PAGE2")
        ingest_channel(db, job, client=first)  # type: ignore[arg-type]
        db.refresh(job)
        assert job.status == "failed"
        assert job.progress.get("next_page_token") == "PAGE2"
        assert job.progress.get("video_ids") == ["vidRESUME0001", "vidRESUME0002"]
        assert first.playlist_tokens == [None, "PAGE2"]

        second = PagingFake(fail_on_token=None)
        ingest_channel(db, job, client=second)  # type: ignore[arg-type]
        db.refresh(job)
        assert job.status == "completed"
        assert second.channel_list_calls == 0
        assert second.playlist_tokens == ["PAGE2"]
        from app.models import Channel

        channel = db.query(Channel).filter_by(youtube_channel_id=cid).one()
        stored = {v.youtube_video_id for v in db.query(Video).filter_by(channel_id=channel.id).all()}
        assert stored == {"vidRESUME0001", "vidRESUME0002", "vidRESUME0003", "vidRESUME0004"}
    finally:
        db.rollback()
        db.execute(text("DELETE FROM transcript_segments WHERE transcript_id IN (SELECT t.id FROM transcripts t JOIN videos v ON v.id = t.video_id JOIN channels c ON c.id = v.channel_id WHERE c.youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM transcripts WHERE video_id IN (SELECT v.id FROM videos v JOIN channels c ON c.id = v.channel_id WHERE c.youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM provider_runs WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid) OR input_ref = '@fakeresume')"), {"cid": cid})
        db.execute(text("DELETE FROM video_performance_metrics WHERE video_id IN (SELECT v.id FROM videos v JOIN channels c ON c.id = v.channel_id WHERE c.youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM video_snapshots WHERE video_id IN (SELECT v.id FROM videos v JOIN channels c ON c.id = v.channel_id WHERE c.youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM videos WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM channel_baselines WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM channel_snapshots WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid)"), {"cid": cid})
        db.execute(text("DELETE FROM api_raw_responses WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref = '@fakeresume' OR channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
        db.execute(text("DELETE FROM api_usage WHERE ingestion_job_id IN (SELECT id FROM ingestion_jobs WHERE input_ref = '@fakeresume' OR channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid))"), {"cid": cid})
        db.execute(text("DELETE FROM ingestion_jobs WHERE channel_id IN (SELECT id FROM channels WHERE youtube_channel_id = :cid) OR input_ref = '@fakeresume'"), {"cid": cid})
        db.execute(text("DELETE FROM channels WHERE youtube_channel_id = :cid"), {"cid": cid})
        db.commit()
        db.close()
        engine.dispose()
