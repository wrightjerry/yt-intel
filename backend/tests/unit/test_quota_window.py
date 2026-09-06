from datetime import datetime, timezone

from app.services.youtube.quota import youtube_quota_day_start


def test_quota_resets_at_pacific_midnight_not_rolling_24h():
    # 9:48am Pacific on 1 Sep 2026 = 16:48 UTC
    now = datetime(2026, 9, 1, 16, 48, tzinfo=timezone.utc)
    start = youtube_quota_day_start(now)
    assert start == datetime(2026, 9, 1, 7, 0, tzinfo=timezone.utc)
    # Last night's ingest at 00:20 UTC (5:20pm PT Aug 31) is before this Pacific day
    yesterday_ingest = datetime(2026, 9, 1, 0, 20, tzinfo=timezone.utc)
    assert yesterday_ingest < start


def test_just_before_pacific_midnight_still_previous_day():
    # 11:59pm PT Aug 31 = Sep 1 06:59 UTC
    now = datetime(2026, 9, 1, 6, 59, tzinfo=timezone.utc)
    start = youtube_quota_day_start(now)
    assert start == datetime(2026, 8, 31, 7, 0, tzinfo=timezone.utc)
