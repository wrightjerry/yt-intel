from app.transcripts.status import matches_transcript_filter, transcript_bucket


def test_no_row_is_missing():
    assert transcript_bucket(status=None, quality=None) == "missing"


def test_open_job_is_pending_even_without_row():
    assert transcript_bucket(status=None, quality=None, job_open=True) == "pending"


def test_open_job_overrides_existing_quality():
    assert transcript_bucket(status="completed", quality="excellent", job_open=True) == "pending"


def test_in_flight_is_pending():
    assert transcript_bucket(status="pending", quality=None) == "pending"
    assert transcript_bucket(status="running", quality=None) == "pending"
    assert transcript_bucket(status="retrying", quality=None) == "pending"


def test_terminal_quality_buckets():
    assert transcript_bucket(status="completed", quality="excellent") == "excellent"
    assert transcript_bucket(status="completed", quality="good") == "good"
    assert transcript_bucket(status="completed", quality="usable") == "usable"
    assert transcript_bucket(status="completed", quality="poor") == "poor"
    assert transcript_bucket(status="failed", quality="failed") == "failed"
    assert transcript_bucket(status="unavailable", quality="unavailable") == "unavailable"


def test_status_overrides_when_quality_missing():
    assert transcript_bucket(status="failed", quality=None) == "failed"
    assert transcript_bucket(status="unavailable", quality=None) == "unavailable"


def test_unknown_completed_quality_is_pending():
    assert transcript_bucket(status="completed", quality=None) == "pending"


def test_complete_filter_matches_analyzable_qualities():
    assert matches_transcript_filter("excellent", "complete") is True
    assert matches_transcript_filter("good", "complete") is True
    assert matches_transcript_filter("usable", "complete") is True
    assert matches_transcript_filter("poor", "complete") is False
    assert matches_transcript_filter("missing", "complete") is False


def test_named_filter_is_exact_and_empty_is_passthrough():
    assert matches_transcript_filter("missing", None) is True
    assert matches_transcript_filter("missing", "") is True
    assert matches_transcript_filter("missing", "missing") is True
    assert matches_transcript_filter("excellent", "missing") is False
    assert matches_transcript_filter("failed", "failed") is True
