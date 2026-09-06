from __future__ import annotations

from datetime import datetime, timezone

_EPOCH = datetime.min.replace(tzinfo=timezone.utc)

VALID_PICKS = ("latest", "oldest", "relevance")


def sort_videos_for_fetch(videos: list, *, pick: str, relative_by_id: dict[str, float | None]) -> list:
    """Order videos before applying the missing-transcript limit.

    latest     — newest published first
    oldest     — first uploads first
    relevance  — highest channel-relative performance first
    """
    items = list(videos)
    if pick == "oldest":
        items.sort(key=lambda v: v.published_at or _EPOCH)
    elif pick == "relevance":
        items.sort(key=lambda v: relative_by_id.get(v.id) if relative_by_id.get(v.id) is not None else -1.0, reverse=True)
    else:
        items.sort(key=lambda v: v.published_at or _EPOCH, reverse=True)
    return items
