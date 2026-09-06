"""ISO 8601 duration parsing tests (YouTube contentDetails.duration)."""

import pytest

from app.metrics.duration import parse_iso8601_duration, is_short


def test_parses_hours_minutes_seconds():
    assert parse_iso8601_duration("PT1H2M10S") == 3730


def test_parses_minutes_only():
    assert parse_iso8601_duration("PT15M") == 900


def test_parses_seconds_only():
    assert parse_iso8601_duration("PT45S") == 45


def test_parses_hours_only():
    assert parse_iso8601_duration("PT2H") == 7200


def test_empty_and_invalid_return_none():
    assert parse_iso8601_duration("") is None
    assert parse_iso8601_duration(None) is None
    assert parse_iso8601_duration("not-a-duration") is None
    assert parse_iso8601_duration("P1D") is None


def test_is_short_uses_threshold():
    assert is_short(60, shorts_max_seconds=60) is True
    assert is_short(61, shorts_max_seconds=60) is False
    assert is_short(None, shorts_max_seconds=60) is False
