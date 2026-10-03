"""External YouTube discovery via existing search.list (not tracked channels)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.discovery.constants import YOUTUBE_RESULTS_PER_QUERY
from app.ingestion.persist import record_usage
from app.logging import get_logger
from app.market.join import _workspace_channels
from app.models import Channel
from app.services.youtube.client import YouTubeAPIError, YouTubeClient

log = get_logger("discovery.youtube")


def tracked_youtube_channel_ids(db: Session, workspace_id: str) -> set[str]:
    channels = _workspace_channels(db, workspace_id)
    return {c.youtube_channel_id for c in channels if c.youtube_channel_id}


def discover_external_youtube(
    db: Session,
    workspace_id: str,
    queries: list[str],
    *,
    client: YouTubeClient,
    job_id: str | None = None,
    max_per_query: int = YOUTUBE_RESULTS_PER_QUERY,
) -> list[dict[str, Any]]:
    """Search YouTube for videos outside the workspace's tracked channels.

    Discovered channels are NOT added as competitors — results are evidence only.
    """
    tracked = tracked_youtube_channel_ids(db, workspace_id)
    out: list[dict[str, Any]] = []
    seen_video_ids: set[str] = set()

    for query in queries:
        q = (query or "").strip()
        if not q:
            continue
        try:
            payload = client.search_list(
                part="snippet",
                q=q,
                type="video",
                maxResults=max_per_query,
                order="relevance",
                relevanceLanguage="en",
                safeSearch="moderate",
            )
        except YouTubeAPIError as exc:
            log.warning("youtube_search_failed", query=q, error=str(exc))
            _record_last_call(db, client, workspace_id=workspace_id, job_id=job_id, ok=False)
            continue

        _record_last_call(db, client, workspace_id=workspace_id, job_id=job_id, ok=True)

        for item in payload.get("items") or []:
            snippet = item.get("snippet") or {}
            video_id = (item.get("id") or {}).get("videoId")
            channel_id = snippet.get("channelId")
            if not video_id or video_id in seen_video_ids:
                continue
            if channel_id and channel_id in tracked:
                continue
            seen_video_ids.add(video_id)
            published_raw = snippet.get("publishedAt")
            published_at = _parse_yt_ts(published_raw)
            out.append(
                {
                    "provider": "youtube",
                    "source_kind": "external_youtube",
                    "external_id": video_id,
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                    "title": snippet.get("title") or video_id,
                    "summary": snippet.get("description") or "",
                    "publisher": snippet.get("channelTitle"),
                    "channel_id": channel_id,
                    "published_at": published_at,
                    "query": q,
                    "raw": {
                        "video_id": video_id,
                        "channel_id": channel_id,
                        "channel_title": snippet.get("channelTitle"),
                    },
                }
            )
    return out


def _record_last_call(
    db: Session,
    client: YouTubeClient,
    *,
    workspace_id: str,
    job_id: str | None,
    ok: bool,
) -> None:
    if not client.calls:
        return
    call = client.calls[-1]
    record_usage(
        db,
        job_id=job_id,
        endpoint=call.get("endpoint") or "search.list",
        quota_units=int(call.get("quota_units") or 100),
        ok=ok and bool(call.get("ok")),
        status_code=call.get("status_code"),
        error=None if ok else "search failed",
        workspace_id=workspace_id,
    )
    if db is not None:
        db.flush()


def _parse_yt_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def is_tracked_channel(db: Session, workspace_id: str, youtube_channel_id: str | None) -> bool:
    if not youtube_channel_id:
        return False
    return (
        db.query(Channel.id)
        .filter(
            Channel.workspace_id == workspace_id,
            Channel.youtube_channel_id == youtube_channel_id,
            Channel.archived_at.is_(None),
        )
        .first()
        is not None
    )
