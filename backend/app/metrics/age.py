from __future__ import annotations

from datetime import datetime

AGE_BUCKETS: tuple[tuple[int, int | None, str], ...] = (
    (0, 7, "0-7d"),
    (8, 30, "8-30d"),
    (31, 90, "31-90d"),
    (91, 180, "91-180d"),
    (181, 365, "181-365d"),
    (366, 730, "1-2y"),
    (731, None, "2y+"),
)


def age_in_days(published_at: datetime, collected_at: datetime) -> int:
    if published_at.tzinfo is None or collected_at.tzinfo is None:
        raise ValueError("published_at and collected_at must be timezone-aware")
    delta = collected_at - published_at
    return max(0, delta.days)


def views_per_day(view_count: int | None, age_days: int | None) -> float | None:
    if view_count is None or age_days is None:
        return None
    return view_count / max(age_days, 1)


def age_bucket(age_days: int | None) -> str | None:
    if age_days is None:
        return None
    for low, high, label in AGE_BUCKETS:
        if high is None:
            if age_days >= low:
                return label
        elif low <= age_days <= high:
            return label
    return None
