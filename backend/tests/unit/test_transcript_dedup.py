from app.transcripts.dedup import should_fetch_transcript


def test_fetch_when_none_exists():
    assert should_fetch_transcript(existing_quality=None, existing_status=None) is True


def test_skip_when_good_transcript_exists():
    assert should_fetch_transcript(existing_quality="excellent", existing_status="completed") is False
    assert should_fetch_transcript(existing_quality="good", existing_status="completed") is False
    assert should_fetch_transcript(existing_quality="usable", existing_status="completed") is False


def test_fetch_when_poor_failed_or_unavailable():
    assert should_fetch_transcript(existing_quality="poor", existing_status="completed") is True
    assert should_fetch_transcript(existing_quality="failed", existing_status="failed") is True
    assert should_fetch_transcript(existing_quality="unavailable", existing_status="unavailable") is True


def test_force_refresh_overrides_good():
    assert should_fetch_transcript(existing_quality="excellent", existing_status="completed", force=True) is True


def test_parser_upgrade_requires_reprocess_not_apify_by_default():
    # Older stored parser version: reprocess from raw, do not pay Apify unless force.
    assert (
        should_fetch_transcript(
            existing_quality="good",
            existing_status="completed",
            stored_parser_version="transcript_v0",
            current_parser_version="transcript_v1",
        )
        is False
    )
    assert (
        should_reprocess_raw := __import__("app.transcripts.dedup", fromlist=["should_reprocess_from_raw"]).should_reprocess_from_raw
    )
    assert should_reprocess_raw(stored_parser_version="transcript_v0", current_parser_version="transcript_v1") is True
