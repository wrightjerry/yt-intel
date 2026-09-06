"""Normalize any Actor payload into timed segments in seconds."""

from app.transcripts.normalize import normalize_transcript


def test_johnvc_timestamped_start_duration():
    item = {
        "video_id": "p8gV_7zFN44",
        "language": "English",
        "language_code": "en",
        "is_generated": False,
        "success": True,
        "timestamped": [
            {"text": "Hello and welcome", "start": 0.08, "duration": 3.5},
            {"text": "to this video", "start": 3.58, "duration": 2.0},
        ],
        "non_timestamped": "Hello and welcome to this video",
    }
    result = normalize_transcript(item)
    assert result.video_id == "p8gV_7zFN44"
    assert result.language == "en"
    assert result.is_auto_generated is False
    assert result.transcript_type == "manual"
    assert len(result.segments) == 2
    assert result.segments[0].start_seconds == 0.08
    assert result.segments[0].end_seconds == 3.58
    assert result.segments[0].duration_seconds == 3.5
    assert result.segments[0].text == "Hello and welcome"


def test_offset_milliseconds_shape():
    item = {
        "videoId": "abc",
        "transcript": [
            {"offset": 12500, "text": "Costco began"},
            {"offset": 16800, "duration": 4100, "text": "in 1998"},
        ],
    }
    result = normalize_transcript(item)
    assert result.segments[0].start_seconds == 12.5
    assert result.segments[1].start_seconds == 16.8
    assert result.segments[1].duration_seconds == 4.1
    assert result.segments[1].end_seconds == 20.9


def test_start_end_nested_transcript():
    item = {
        "transcript": {
            "language": "en",
            "segments": [
                {"start": 0.0, "end": 4.82, "text": "Most people think Costco..."},
                {"start": 4.82, "end": 9.13, "text": "But that isn't actually..."},
            ],
        }
    }
    result = normalize_transcript(item)
    assert result.language == "en"
    assert result.segments[0].duration_seconds == 4.82
    assert result.segments[1].end_seconds == 9.13


def test_srt_string_payload():
    item = {
        "srt": (
            "1\n"
            "00:00:00,080 --> 00:00:03,580\n"
            "Hello and welcome\n"
            "\n"
            "2\n"
            "00:00:03,580 --> 00:00:05,580\n"
            "to this video\n"
        )
    }
    result = normalize_transcript(item)
    assert len(result.segments) == 2
    assert result.segments[0].start_seconds == 0.08
    assert result.segments[0].end_seconds == 3.58
    assert result.segments[1].text == "to this video"


def test_missing_fields_stay_none_not_invented():
    result = normalize_transcript({"timestamped": [{"text": "hi", "start": 0, "duration": 1}]})
    assert result.language is None
    assert result.is_auto_generated is None
    assert result.video_id is None


def test_empty_payload_has_no_segments():
    result = normalize_transcript({"success": False, "error_message": "No transcript"})
    assert result.segments == []
    assert result.success is False


def test_real_johnvc_actor_payload():
    import json
    from pathlib import Path

    item = json.loads(Path("tests/fixtures/apify_johnvc_item.json").read_text())
    result = normalize_transcript(item)
    assert result.video_id == "Qbe0I3X6R-o"
    assert result.language == "en"
    assert result.is_auto_generated is True
    assert result.transcript_type == "generated"
    assert result.success is True
    assert result.segments[0].start_seconds == 0.48
    assert result.segments[0].end_seconds == 6.0
    assert result.segments[1].text.startswith(">> How did YouTube")
    assert result.keywords == ["Story of YouTube", "youtube documentary", "youtube"]
    assert result.categories == ["Education"]
