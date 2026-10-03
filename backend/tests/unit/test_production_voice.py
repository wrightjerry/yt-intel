"""Unit tests for Phase 8C voice helpers."""

from app.production.elevenlabs_client import estimate_duration_ms, friendly_elevenlabs_error


def test_estimate_duration_from_words():
    # ~10 words at 150 wpm ≈ 4s → 4000ms, floored by max(1000, ...)
    ms = estimate_duration_ms("one two three four five six seven eight nine ten")
    assert ms >= 1000
    assert ms == 4000


def test_estimate_duration_fallback_seconds():
    ms = estimate_duration_ms("", fallback_seconds=12)
    assert ms == 12000


def test_estimate_duration_empty_defaults_one_second():
    assert estimate_duration_ms("") == 1000


def test_friendly_402_library_voice():
    body = (
        '{"detail":{"type":"payment_required","code":"paid_plan_required",'
        '"message":"Free users cannot use library voices via the API. '
        'Please upgrade your subscription to use this voice.","status":"payment_required"}}'
    )
    msg = friendly_elevenlabs_error(402, body)
    assert "paid ElevenLabs plan" in msg
    assert "HTTP 402" not in msg
    assert "detail" not in msg


def test_friendly_401():
    assert "API key is invalid" in friendly_elevenlabs_error(401, "{}")
