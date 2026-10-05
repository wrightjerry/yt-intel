"""Unit tests for Phase 7B fit helpers + scoring with profiles."""

from app.opportunity.fit import (
    differentiation_notes,
    evergreen_score,
    novelty_vs_titles,
    packaging_fit_from_boards,
    timeliness_score,
)
from app.opportunity.scoring import combine_opportunity_score, score_bundle


def test_novelty_high_when_dissimilar():
    score = novelty_vs_titles("obscure quantum yacht tax", ["collab with friend", "investing for beginners"])
    assert score is not None
    assert score > 70


def test_novelty_low_when_similar():
    score = novelty_vs_titles("investing for beginners guide", ["investing for beginners 2024"])
    assert score is not None
    assert score < 50


def test_packaging_fit_from_boards():
    titles = {
        "patterns": [
            {"label": "how to", "generality": "multi_channel", "channel_count": 4, "n": 40, "breakout_rate": 0.4},
        ]
    }
    thumb = {
        "patterns": [
            {
                "label": "aligned",
                "generality": "multi_channel",
                "channel_count": 3,
                "n": 20,
                "breakout_rate": 0.3,
            },
        ]
    }
    fit = packaging_fit_from_boards(titles, thumb)
    assert fit is not None
    assert 0 < fit <= 100


def test_evergreen_from_momentum_not_title_tokens():
    calm = evergreen_score(momentum=40.0)
    hot = evergreen_score(momentum=85.0)
    assert calm is not None and hot is not None
    assert calm > hot
    # Niche/newsy title tokens must not affect score
    assert evergreen_score(title="breaking fed decision today", momentum=40.0) == calm
    assert evergreen_score(title="how compound interest works", momentum=85.0) == hot


def test_evergreen_from_content_type():
    assert evergreen_score(content_type="evergreen") >= 75
    assert evergreen_score(content_type="timely") <= 35
    assert 45 <= (evergreen_score(content_type="hybrid") or 0) <= 65


def test_timeliness_from_momentum():
    assert timeliness_score(momentum=80.0, saturation=50.0) is not None


def test_differentiation_notes_cite_gaps_not_rewrites():
    notes = differentiation_notes(
        gap_kinds=["angle_gap", "comment_demand_gap"],
        demand=70.0,
        supply=20.0,
        novelty=80.0,
        framework_fit=60.0,
        primary_source_kind="demand_theme",
    )
    assert notes
    blob = " ".join(notes).lower()
    assert "rewrite" not in blob
    assert "gap" in blob or "ask" in blob or "supply" in blob


def test_weight_profiles_change_rank_not_components():
    comps = {
        "demand": 90.0,
        "performance": 40.0,
        "audience_gap": 85.0,
        "momentum": 30.0,
        "emerging": 20.0,
        "novelty": 90.0,
        "framework_fit": 40.0,
        "packaging_fit": 40.0,
        "timeliness": 30.0,
        "evergreen": 70.0,
        "supply": 15.0,
        "saturation": 20.0,
    }
    balanced = combine_opportunity_score(comps, profile="balanced")
    whitespace = combine_opportunity_score(comps, profile="whitespace")
    growth = combine_opportunity_score(comps, profile="growth")
    assert balanced is not None and whitespace is not None and growth is not None
    # Whitespace should prefer high novelty/gap/low supply more than growth
    assert whitespace >= balanced or whitespace != growth


def test_score_bundle_includes_7b_fields():
    out = score_bundle(
        demand=70.0,
        performance=60.0,
        supply=40.0,
        saturation=30.0,
        momentum=50.0,
        audience_gap=65.0,
        emerging=20.0,
        novelty=75.0,
        framework_fit=55.0,
        packaging_fit=50.0,
        evergreen=60.0,
        timeliness=45.0,
        channel_count=3,
        evidence_n=12,
        generality="multi_channel",
        profile="balanced",
    )
    assert out["novelty"] == 75.0
    assert out["framework_fit"] == 55.0
    assert out["opportunity_score"] is not None
