"""Unit tests for Phase 6B pattern helpers."""

from app.market.patterns import (
    classify_generality,
    concentration_flag,
    robustness_hint,
)


def test_insufficient_when_small_n():
    assert classify_generality(n=5, channel_count=5, channels_positive=5) == "insufficient_evidence"


def test_insufficient_when_few_channels():
    assert classify_generality(n=50, channel_count=2, channels_positive=2) == "insufficient_evidence"


def test_multi_channel():
    assert (
        classify_generality(n=30, channel_count=5, channels_positive=3) == "multi_channel"
    )


def test_channel_specific_one_positive():
    assert (
        classify_generality(n=30, channel_count=5, channels_positive=1) == "channel_specific"
    )


def test_channel_specific_breakout_mass():
    assert (
        classify_generality(
            n=40,
            channel_count=5,
            channels_positive=4,
            max_breakout_channel_share=0.75,
        )
        == "channel_specific"
    )


def test_concentration_flag():
    assert concentration_flag({"a": 6, "b": 4}) is True
    assert concentration_flag({"a": 4, "b": 4, "c": 2}) is False


def test_robustness_hint_components():
    h = robustness_hint(channel_count=4, n=22, channels_positive=3)
    assert h == {"channel_count": 4, "n": 22, "channels_positive": 3}
