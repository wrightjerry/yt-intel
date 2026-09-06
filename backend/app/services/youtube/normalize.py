from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.metrics.duration import parse_iso8601_duration
from app.services.youtube.resolver import ChannelRef, parse_channel_input


def pick_thumbnail(thumbnails: dict | None) -> str | None:
    if not thumbnails:
        return None
    for key in ("maxres", "standard", "high", "medium", "default"):
        url = (thumbnails.get(key) or {}).get("url")
        if url:
            return url
    return None


def parse_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    if n < 0:
        return None
    return n


def parse_yt_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def normalize_channel(item: dict[str, Any]) -> dict[str, Any]:
    snippet = item.get("snippet") or {}
    stats = item.get("statistics") or {}
    content = item.get("contentDetails") or {}
    related = content.get("relatedPlaylists") or {}
    hidden = bool(stats.get("hiddenSubscriberCount"))
    subs = None if hidden else parse_int(stats.get("subscriberCount"))
    return {
        "youtube_channel_id": item["id"],
        "title": snippet.get("title") or "",
        "description": snippet.get("description"),
        "custom_url": snippet.get("customUrl"),
        "country": snippet.get("country"),
        "thumbnail_url": pick_thumbnail(snippet.get("thumbnails")),
        "uploads_playlist_id": related.get("uploads"),
        "subscriber_count": subs,
        "hidden_subscriber_count": hidden,
        "video_count": parse_int(stats.get("videoCount")),
        "view_count": parse_int(stats.get("viewCount")),
        "published_at": parse_yt_datetime(snippet.get("publishedAt")),
    }


def normalize_video(item: dict[str, Any]) -> dict[str, Any]:
    snippet = item.get("snippet") or {}
    stats = item.get("statistics") or {}
    details = item.get("contentDetails") or {}
    status = item.get("status") or {}
    topics = item.get("topicDetails") or {}
    duration_iso = details.get("duration")
    likes_hidden = "likeCount" not in stats
    comments_hidden = "commentCount" not in stats
    return {
        "youtube_video_id": item["id"],
        "channel_youtube_id": snippet.get("channelId"),
        "title": snippet.get("title") or "",
        "description": snippet.get("description"),
        "published_at": parse_yt_datetime(snippet.get("publishedAt")),
        "thumbnail_url": pick_thumbnail(snippet.get("thumbnails")),
        "duration_iso": duration_iso,
        "duration_seconds": parse_iso8601_duration(duration_iso),
        "category_id": snippet.get("categoryId"),
        "tags": snippet.get("tags") or None,
        "default_language": snippet.get("defaultLanguage"),
        "default_audio_language": snippet.get("defaultAudioLanguage"),
        "live_broadcast_content": snippet.get("liveBroadcastContent"),
        "privacy_status": status.get("privacyStatus"),
        "embeddable": status.get("embeddable"),
        "topic_categories": topics.get("topicCategories"),
        "view_count": parse_int(stats.get("viewCount")),
        "like_count": None if likes_hidden else parse_int(stats.get("likeCount")),
        "comment_count": None if comments_hidden else parse_int(stats.get("commentCount")),
    }


def playlist_video_ids(page: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for item in page.get("items") or []:
        vid = (item.get("contentDetails") or {}).get("videoId")
        status = ((item.get("status") or {}).get("privacyStatus")) or "public"
        if vid:
            ids.append(vid)
        # keep private/unlisted IDs; videos.list will omit them if inaccessible
        _ = status
    return ids
