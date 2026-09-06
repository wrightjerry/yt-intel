from app.transcripts.cleanup import clean_segment_text, clean_segments
from app.transcripts.types import TimedSegment


def test_strips_music_and_applause_tags():
    assert clean_segment_text(" [Music] Hello there ") == "Hello there"
    assert clean_segment_text("[Applause] The company") == "The company"
    assert clean_segment_text("[Laughter]") == ""


def test_collapses_whitespace_without_rewriting_speech():
    text = "The company lost   basically\n\neight billion dollars..."
    assert clean_segment_text(text) == "The company lost basically eight billion dollars..."


def test_does_not_polish_or_correct_wording():
    original = "The company lost basically eight billion dollars..."
    assert clean_segment_text(original) == original


def test_drops_segments_that_become_empty_after_cleanup():
    segs = [
        TimedSegment(start_seconds=0, end_seconds=1, duration_seconds=1, text="[Music]"),
        TimedSegment(start_seconds=1, end_seconds=3, duration_seconds=2, text="Hello"),
    ]
    cleaned = clean_segments(segs)
    assert len(cleaned) == 1
    assert cleaned[0].text == "Hello"
