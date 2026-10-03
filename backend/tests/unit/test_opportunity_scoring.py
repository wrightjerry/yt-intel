"""Unit tests for Phase 7A opportunity scoring."""

from app.opportunity.scoring import (
    audience_gap_score,
    band_score,
    combine_opportunity_score,
    confidence_score,
    demand_score_from_theme,
    performance_score_from_metrics,
    score_bundle,
    supply_score_from_n,
)


def test_band_score_known():
    assert band_score("High") == 85.0
    assert band_score("Low") == 25.0
    assert band_score("Unknown") is None
    assert band_score(None) is None


def test_demand_score_scales_with_channels_and_volume():
    thin = demand_score_from_theme(
        comment_count_sum=5, channel_count=1, score_max=40, family="praise"
    )
    strong = demand_score_from_theme(
        comment_count_sum=200, channel_count=5, score_max=80, family="request"
    )
    assert 0 <= thin <= 100
    assert 0 <= strong <= 100
    assert strong > thin


def test_supply_score_from_n():
    assert supply_score_from_n(0) == 10.0
    assert supply_score_from_n(3) == 25.0
    assert supply_score_from_n(40) == 90.0
    assert supply_score_from_n(None, band="Med") == 55.0


def test_audience_gap_high_when_demand_high_supply_low():
    gap = audience_gap_score(demand=90.0, supply=20.0)
    assert gap is not None
    assert gap > 70


def test_combine_opportunity_subtracts_supply():
    high = combine_opportunity_score(
        {
            "demand": 80.0,
            "performance": 70.0,
            "audience_gap": 75.0,
            "momentum": 50.0,
            "emerging": 40.0,
            "supply": 10.0,
            "saturation": 10.0,
        },
        profile="balanced",
    )
    low = combine_opportunity_score(
        {
            "demand": 80.0,
            "performance": 70.0,
            "audience_gap": 75.0,
            "momentum": 50.0,
            "emerging": 40.0,
            "supply": 90.0,
            "saturation": 90.0,
        },
        profile="balanced",
    )
    assert high is not None and low is not None
    assert high > low


def test_confidence_penalizes_thin_sample():
    strong = confidence_score(
        channel_count=5,
        evidence_n=25,
        generality="multi_channel",
        null_components=0,
        total_components=7,
    )
    thin = confidence_score(
        channel_count=1,
        evidence_n=1,
        generality="insufficient_evidence",
        null_components=4,
        total_components=7,
    )
    assert strong > thin


def test_score_bundle_separates_opportunity_and_confidence():
    out = score_bundle(
        demand=70.0,
        performance=60.0,
        supply=40.0,
        saturation=30.0,
        momentum=50.0,
        audience_gap=65.0,
        emerging=20.0,
        channel_count=3,
        evidence_n=12,
        generality="multi_channel",
        profile="balanced",
    )
    assert "opportunity_score" in out
    assert "confidence_score" in out
    assert out["opportunity_score"] is not None
    assert out["confidence_score"] is not None
    assert out["demand"] == 70.0


def test_performance_none_when_no_metrics():
    assert (
        performance_score_from_metrics(median_rel=None, breakout_rate=None, channel_count=3)
        is None
    )
    assert (
        performance_score_from_metrics(median_rel=1.6, breakout_rate=0.2, channel_count=4)
        is not None
    )
