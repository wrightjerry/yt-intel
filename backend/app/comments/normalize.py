from __future__ import annotations

from datetime import datetime, timezone

from app.comments.types import NormalizedComment

SOURCE = "youtube.data_api.v3"


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _author_channel_id(snippet: dict) -> str | None:
    ch = snippet.get("authorChannelId")
    if isinstance(ch, dict):
        return ch.get("value")
    if isinstance(ch, str):
        return ch
    return None


def normalize_comment_resource(
    item: dict,
    *,
    video_youtube_id: str,
    reply_count: int = 0,
) -> NormalizedComment:
    snippet = item.get("snippet") or {}
    parent = snippet.get("parentId")
    text = snippet.get("textDisplay") or snippet.get("textOriginal") or ""
    return NormalizedComment(
        youtube_comment_id=str(item.get("id") or ""),
        video_youtube_id=snippet.get("videoId") or video_youtube_id,
        parent_youtube_id=parent,
        author_display_name=snippet.get("authorDisplayName"),
        author_channel_id=_author_channel_id(snippet),
        text_raw=str(text),
        like_count=int(snippet.get("likeCount") or 0),
        published_at=_parse_dt(snippet.get("publishedAt")),
        updated_at=_parse_dt(snippet.get("updatedAt")),
        reply_count=0 if parent else reply_count,
        is_reply=bool(parent),
        source=SOURCE,
        raw_payload=item,
    )


def comments_from_thread(thread: dict) -> list[NormalizedComment]:
    snippet = thread.get("snippet") or {}
    video_id = snippet.get("videoId") or ""
    total_replies = int(snippet.get("totalReplyCount") or 0)
    rows: list[NormalizedComment] = []
    top = snippet.get("topLevelComment")
    if isinstance(top, dict):
        rows.append(
            normalize_comment_resource(top, video_youtube_id=video_id, reply_count=total_replies)
        )
    replies = (thread.get("replies") or {}).get("comments") or []
    for item in replies:
        if isinstance(item, dict):
            rows.append(normalize_comment_resource(item, video_youtube_id=video_id))
    return rows
