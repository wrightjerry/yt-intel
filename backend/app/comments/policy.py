from __future__ import annotations

from datetime import datetime

POLICY_LIMITS: dict[str, int | None] = {
    "top_100": 100,
    "top_250": 250,
    "top_500": 500,
    "all": None,
}

OUTLIER_BUCKETS = {"major_outlier", "breakout", "strong"}


def page_limit(policy: str) -> int | None:
    if policy not in POLICY_LIMITS:
        raise ValueError(f"unknown comment policy: {policy}")
    return POLICY_LIMITS[policy]


def select_videos_for_comments(
    videos: list,
    *,
    target: str,
    relative_by_id: dict[str, float | None],
    bucket_by_id: dict[str, str | None],
    video_ids: list[str] | None = None,
    published_after: datetime | None = None,
    published_before: datetime | None = None,
) -> list:
    items = list(videos)
    if target == "selected" and video_ids:
        wanted = set(video_ids)
        return [v for v in items if v.id in wanted]
    if target == "outliers":
        return [v for v in items if bucket_by_id.get(v.id) in OUTLIER_BUCKETS]
    if target == "top_10":
        return _by_relative(items, relative_by_id, fraction=0.10, reverse=True)
    if target == "bottom_20":
        return _by_relative(items, relative_by_id, fraction=0.20, reverse=False)
    if target == "date_range":
        return [v for v in items if _in_range(v.published_at, published_after, published_before)]
    return items


def _in_range(published: datetime | None, after: datetime | None, before: datetime | None) -> bool:
    if published is None:
        return False
    if after is not None and published < after:
        return False
    if before is not None and published > before:
        return False
    return True


def _by_relative(videos: list, relative_by_id: dict[str, float | None], *, fraction: float, reverse: bool) -> list:
    ranked = sorted(
        videos,
        key=lambda v: relative_by_id.get(v.id) if relative_by_id.get(v.id) is not None else -1.0,
        reverse=reverse,
    )
    if not ranked:
        return []
    n = max(1, int(round(len(ranked) * fraction)))
    return ranked[:n]
