from __future__ import annotations

from datetime import datetime
from statistics import median as _median
from typing import Any

import numpy as np

from app.config import Settings, get_settings


def median_views(values: list[int | float]) -> float | None:
    if not values:
        return None
    return float(_median(values))


def mean_views(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(values))


def sample_std(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    return float(np.std(values, ddof=1))


def mad(values: list[float]) -> float | None:
    if not values:
        return None
    med = float(_median(values))
    return float(_median([abs(x - med) for x in values]))


def relative_performance(view_count: int | float | None, median: float | None) -> float | None:
    if view_count is None or median is None or median == 0:
        return None
    return float(view_count) / float(median)


def percentile_rank(value: int | float, all_values: list[int | float]) -> float | None:
    """Percent of *other* values that are <= this value."""
    others = list(all_values)
    # remove one occurrence of value (the video itself)
    removed = False
    remaining: list[int | float] = []
    for v in others:
        if not removed and v == value:
            removed = True
            continue
        remaining.append(v)
    if not remaining:
        return None
    below_or_equal = sum(1 for v in remaining if v <= value)
    return 100.0 * below_or_equal / len(remaining)


def z_score(value: float, values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mu = mean_views(values)
    std = sample_std(values)
    if mu is None or std is None or std == 0:
        return None
    return (value - mu) / std


def robust_z_score(value: float, values: list[float]) -> float | None:
    if not values:
        return None
    med = median_views(values)
    deviation = mad(values)
    if med is None or deviation is None or deviation == 0:
        return None
    return 0.6745 * (value - med) / deviation


def classify_performance(ratio: float | None, settings: Settings | None = None) -> str | None:
    if ratio is None:
        return None
    s = settings or get_settings()
    if ratio < s.bucket_severe:
        return "severe_underperformer"
    if ratio < s.bucket_under:
        return "underperformer"
    if ratio < s.bucket_normal:
        return "normal"
    if ratio < s.bucket_strong:
        return "strong"
    if ratio < s.bucket_major:
        return "major_outlier"
    return "breakout"


def _as_datetime(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def rolling_predecessor_median(
    videos: list[dict[str, Any]],
    *,
    video_id: str,
    n: int,
    min_n: int,
) -> float | None:
    """Median views of up to N earlier videos. Excludes the target video."""
    ordered = sorted(videos, key=lambda v: _as_datetime(v["published_at"]))
    target_idx = next((i for i, v in enumerate(ordered) if v["id"] == video_id), None)
    if target_idx is None:
        return None
    predecessors = ordered[:target_idx][-n:]
    counts = [v["view_count"] for v in predecessors if v.get("view_count") is not None]
    if len(counts) < min_n:
        return None
    return median_views(counts)
