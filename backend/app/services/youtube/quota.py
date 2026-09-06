from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

YOUTUBE_QUOTA_TZ = ZoneInfo("America/Los_Angeles")


def youtube_quota_day_start(now: datetime | None = None) -> datetime:
    """Google resets Data API quota at midnight Pacific Time, not a rolling 24h window."""
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    local = now_utc.astimezone(YOUTUBE_QUOTA_TZ)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start_local.astimezone(timezone.utc)
