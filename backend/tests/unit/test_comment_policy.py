from datetime import datetime, timezone

from app.comments.policy import POLICY_LIMITS, page_limit, select_videos_for_comments


class V:
    def __init__(self, id, published=None, rel=None, bucket=None):
        self.id = id
        self.published_at = published
        self._rel = rel
        self._bucket = bucket


def test_named_policies_map_to_page_caps():
    assert page_limit("top_100") == 100
    assert page_limit("top_250") == 250
    assert page_limit("top_500") == 500
    assert page_limit("all") == POLICY_LIMITS["all"]


def test_outliers_use_strong_and_above():
    videos = [V("a", bucket="breakout"), V("b", bucket="normal"), V("c", bucket="strong")]
    picked = select_videos_for_comments(videos, target="outliers", relative_by_id={}, bucket_by_id={"a": "breakout", "b": "normal", "c": "strong"})
    assert [v.id for v in picked] == ["a", "c"]


def test_top_10_percent_by_relative_performance():
    videos = [V(str(i), rel=float(i)) for i in range(10)]
    rel = {str(i): float(i) for i in range(10)}
    picked = select_videos_for_comments(videos, target="top_10", relative_by_id=rel, bucket_by_id={})
    assert [v.id for v in picked] == ["9"]


def test_bottom_20_percent():
    videos = [V(str(i), rel=float(i)) for i in range(10)]
    rel = {str(i): float(i) for i in range(10)}
    picked = select_videos_for_comments(videos, target="bottom_20", relative_by_id=rel, bucket_by_id={})
    assert [v.id for v in picked] == ["0", "1"]


def test_date_range_filters_published_at():
    jan = datetime(2026, 1, 15, tzinfo=timezone.utc)
    mar = datetime(2026, 3, 15, tzinfo=timezone.utc)
    videos = [V("jan", published=jan), V("mar", published=mar)]
    picked = select_videos_for_comments(
        videos,
        target="date_range",
        relative_by_id={},
        bucket_by_id={},
        published_after=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )
    assert [v.id for v in picked] == ["mar"]
