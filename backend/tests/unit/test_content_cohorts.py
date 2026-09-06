# backend/tests/unit/test_content_cohorts.py
from app.content.cohorts import cohort_key_for_bucket, median, mode_with_share, summarize_cohort


def test_cohort_key_maps_structure_filters():
    assert cohort_key_for_bucket("breakout") == "breakout"
    assert cohort_key_for_bucket("strong") == "breakout"
    assert cohort_key_for_bucket("major_outlier") == "breakout"
    assert cohort_key_for_bucket("normal") == "normal"
    assert cohort_key_for_bucket("underperformer") == "under"
    assert cohort_key_for_bucket("severe_underperformer") == "under"
    assert cohort_key_for_bucket(None) is None
    assert cohort_key_for_bucket("unknown") is None


def test_median_even_odd():
    assert median([1.0, 3.0, 2.0]) == 2.0
    assert median([1.0, 2.0, 3.0, 4.0]) == 2.5
    assert median([]) is None


def test_mode_with_share():
    label, share = mode_with_share(["ladder", "ladder", "playbook"])
    assert label == "ladder"
    assert share == 2 / 3


def test_summarize_empty():
    out = summarize_cohort([])
    assert out["n"] == 0
    assert out["top_archetype"] is None
    assert out["videos"] == []


def test_summarize_hook_and_archetype():
    rows = [
        {
            "id": "a",
            "title": "A",
            "relative_performance": 3.0,
            "performance_bucket": "breakout",
            "hook_seconds": 10.0,
            "archetype": "ladder",
            "hook_devices": ["pov_scenario", "contradiction"],
            "first_stake_start": 5.0,
        },
        {
            "id": "b",
            "title": "B",
            "relative_performance": 2.0,
            "performance_bucket": "strong",
            "hook_seconds": 30.0,
            "archetype": "ladder",
            "hook_devices": ["pov_scenario"],
            "first_stake_start": 15.0,
        },
        {
            "id": "c",
            "title": "C",
            "relative_performance": 1.0,
            "performance_bucket": "breakout",
            "hook_seconds": 20.0,
            "archetype": "playbook",
            "hook_devices": [],
            "first_stake_start": None,
        },
    ]
    out = summarize_cohort(rows)
    assert out["n"] == 3
    assert out["median_hook_seconds"] == 20.0
    assert out["top_archetype"] == "ladder"
    assert abs(out["top_archetype_share"] - 2 / 3) < 1e-9
    assert out["top_hook_device"] == "pov_scenario"
    assert out["top_hook_device_share"] == 1.0
    assert out["median_first_stake_start"] == 10.0
