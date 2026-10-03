"""Unit tests for Phase 8B narrator duration helpers."""

import pytest

from app.production.duration import duration_report, estimate_minutes, target_words
from app.production.script_passes.helpers import map_story_function_to_role, sum_beat_seconds


def test_target_words_bands_at_145_wpm():
    wpm = 145.0
    assert target_words(11, wpm) == 1595
    assert target_words(15, wpm) == 2175
    assert target_words(20, wpm) == 2900


def test_estimate_minutes():
    assert estimate_minutes(2175, 145) == pytest.approx(15.0, abs=0.05)


def test_duration_report_under_target():
    report = duration_report(
        word_count=710,
        narrator_wpm=145,
        target_minutes=15,
        duration_min_minutes=11,
        duration_max_minutes=20,
    )
    assert "UNDER_TARGET" in report["flags"]
    assert report["estimated_minutes"] < 11


def test_duration_report_within_range():
    report = duration_report(
        word_count=2175,
        narrator_wpm=145,
        target_minutes=15,
        duration_min_minutes=11,
        duration_max_minutes=20,
    )
    assert "WITHIN_RANGE" in report["flags"]


def test_duration_report_shorter_justified():
    # Justified flag still exists for tooling, but product floor is enforced upstream.
    report = duration_report(
        word_count=1000,
        narrator_wpm=145,
        target_minutes=15,
        duration_min_minutes=11,
        duration_max_minutes=20,
        shorter_runtime_justified=True,
        shorter_rationale="Story complete near floor",
    )
    assert "SHORTER_RUNTIME_JUSTIFIED" in report["flags"]


def test_map_story_function_to_role():
    assert map_story_function_to_role("REVEAL") == "turn"
    assert map_story_function_to_role("hook") == "hook"
    assert map_story_function_to_role("PAYOFF") == "payoff"


def test_sum_beat_seconds():
    beats = [{"estimated_seconds": 20}, {"approx_seconds": 30}, {}]
    assert sum_beat_seconds(beats) == 50
