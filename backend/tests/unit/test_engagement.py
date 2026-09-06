"""Engagement proxy tests."""

from app.metrics.engagement import comments_per_1000, engagement_proxy, likes_per_1000


def test_rates_null_when_views_missing_or_zero():
    assert likes_per_1000(10, 0) is None
    assert likes_per_1000(10, None) is None
    assert likes_per_1000(None, 1000) is None


def test_likes_and_comments_per_thousand():
    assert likes_per_1000(50, 1000) == 50.0
    assert comments_per_1000(5, 1000) == 5.0


def test_engagement_proxy_coalesces_missing_to_zero_inside_proxy_only():
    assert engagement_proxy(likes=None, comments=10, views=1000) == 10.0
    assert engagement_proxy(likes=10, comments=None, views=1000) == 10.0
    assert engagement_proxy(likes=10, comments=10, views=1000) == 20.0
