from app.transcripts.content_format import classify_content_format


def test_short_when_duration_at_or_under_60():
    assert classify_content_format(duration_seconds=45, live_broadcast_content="none") == "short"
    assert classify_content_format(duration_seconds=60, is_short=True) == "short"


def test_live_and_premiere():
    assert classify_content_format(duration_seconds=3600, live_broadcast_content="live") == "live"
    assert classify_content_format(duration_seconds=3600, live_broadcast_content="upcoming") == "premiere"


def test_long_form_standard_upload():
    assert classify_content_format(duration_seconds=1200, live_broadcast_content="none") == "long_form"


def test_unknown_when_duration_missing():
    assert classify_content_format(duration_seconds=None, live_broadcast_content="none") == "unknown"
