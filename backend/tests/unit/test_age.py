"""Age bucket and views-per-day tests."""

from datetime import datetime, timedelta, timezone

from app.metrics.age import age_bucket, age_in_days, views_per_day


def test_age_in_days_floors_and_clamps():
    published = datetime(2026, 1, 1, tzinfo=timezone.utc)
    collected = datetime(2026, 1, 10, 15, 0, tzinfo=timezone.utc)
    assert age_in_days(published, collected) == 9


def test_age_in_days_same_day_is_zero():
    t = datetime(2026, 8, 31, 10, 0, tzinfo=timezone.utc)
    assert age_in_days(published_at=t, collected_at=t) == 0


def test_views_per_day_uses_min_age_one():
    assert views_per_day(900, 0) == 900.0
    assert views_per_day(900, 9) == 100.0
    assert views_per_day(None, 9) is None


def test_age_buckets():
    assert age_bucket(0) == "0-7d"
    assert age_bucket(7) == "0-7d"
    assert age_bucket(8) == "8-30d"
    assert age_bucket(30) == "8-30d"
    assert age_bucket(31) == "31-90d"
    assert age_bucket(90) == "31-90d"
    assert age_bucket(91) == "91-180d"
    assert age_bucket(180) == "91-180d"
    assert age_bucket(181) == "181-365d"
    assert age_bucket(365) == "181-365d"
    assert age_bucket(366) == "1-2y"
    assert age_bucket(730) == "1-2y"
    assert age_bucket(731) == "2y+"
