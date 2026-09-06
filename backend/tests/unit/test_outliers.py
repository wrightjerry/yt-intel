"""Relative performance, robust stats, rolling median, buckets."""

import math

import pytest

from app.metrics.outliers import (
    classify_performance,
    mean_views,
    median_views,
    percentile_rank,
    relative_performance,
    robust_z_score,
    rolling_predecessor_median,
    sample_std,
    z_score,
)


def test_median_odd_and_even():
    assert median_views([10, 30, 20]) == 20
    assert median_views([10, 20, 30, 40]) == 25
    assert median_views([]) is None


def test_relative_performance_vs_channel_median():
    assert relative_performance(200, 100) == 2.0
    assert relative_performance(50, 100) == 0.5
    assert relative_performance(100, 0) is None
    assert relative_performance(100, None) is None
    assert relative_performance(None, 100) is None


def test_mean_and_sample_std():
    assert mean_views([10.0, 20.0, 30.0]) == 20.0
    assert sample_std([10.0]) is None
    std = sample_std([10.0, 20.0, 30.0])
    assert std is not None
    assert math.isclose(std, 10.0)


def test_percentile_rank_average_ties():
    # 100 is greater than 10,20,30 and equal to itself among others? others = [10,20,30]
    # percentage of other values <= 100 → 3/3 = 100
    assert percentile_rank(100, [10, 20, 30, 100]) == 100.0
    # 20 vs others 10, 30, 100 → only 10 <= 20 → 1/3
    rank = percentile_rank(20, [10, 20, 30, 100])
    assert math.isclose(rank, 100 / 3)


def test_z_score_and_robust_z():
    xs = [10.0, 20.0, 30.0, 40.0, 50.0]
    z = z_score(50.0, xs)
    assert z is not None and z > 0
    rz = robust_z_score(50.0, xs)
    assert rz is not None and rz > 0
    assert robust_z_score(30.0, [30.0, 30.0, 30.0]) is None  # MAD = 0


def test_performance_buckets():
    assert classify_performance(0.4) == "severe_underperformer"
    assert classify_performance(0.5) == "underperformer"
    assert classify_performance(0.8) == "normal"
    assert classify_performance(1.25) == "strong"
    assert classify_performance(2.0) == "major_outlier"
    assert classify_performance(4.0) == "breakout"
    assert classify_performance(None) is None


def test_rolling_predecessor_median_excludes_self():
    videos = [
        {"id": "a", "published_at": "2024-01-01", "view_count": 100},
        {"id": "b", "published_at": "2024-02-01", "view_count": 200},
        {"id": "c", "published_at": "2024-03-01", "view_count": 300},
        {"id": "d", "published_at": "2024-04-01", "view_count": 999},
    ]
    med = rolling_predecessor_median(videos, video_id="d", n=20, min_n=3)
    assert med == 200  # 100,200,300
    assert rolling_predecessor_median(videos, video_id="b", n=20, min_n=3) is None
