from app.transcripts.quality import score_transcript
from app.transcripts.types import TimedSegment


def test_excellent_full_coverage_english():
    words = "the company began in nineteen ninety eight and the market was already crowded " * 80
    # 1200s video, last stamp near the end, plenty of words, monotonic
    starts = list(range(0, 1180, 5))
    segs = []
    chunk = words.split()
    for i, start in enumerate(starts):
        piece = " ".join(chunk[i * 2 : i * 2 + 8]) or "the company continued"
        end = start + 5
        segs.append(TimedSegment(start_seconds=float(start), end_seconds=float(end), duration_seconds=5.0, text=piece))
    result = score_transcript(segs, video_duration_seconds=1200, expected_language="en")
    assert result.coverage_ratio is not None
    assert result.coverage_ratio > 0.95
    assert result.score >= 85
    assert result.status == "excellent"


def test_poor_coverage_when_transcript_ends_early():
    segs = [
        TimedSegment(start_seconds=0, end_seconds=5, duration_seconds=5, text="the company began in 1998 with a simple idea"),
        TimedSegment(start_seconds=5, end_seconds=10, duration_seconds=5, text="and the market was already crowded then"),
        TimedSegment(start_seconds=306, end_seconds=311, duration_seconds=5, text="that is all we have for now folks"),
    ]
    result = score_transcript(segs, video_duration_seconds=1200, expected_language="en")
    assert result.coverage_ratio is not None
    assert result.coverage_ratio < 0.3
    assert result.status in {"poor", "failed"}


def test_low_word_count_on_long_video_is_not_excellent():
    segs = [
        TimedSegment(start_seconds=0, end_seconds=4, duration_seconds=4, text="hello there friends"),
        TimedSegment(start_seconds=1190, end_seconds=1195, duration_seconds=5, text="goodbye now"),
    ]
    result = score_transcript(segs, video_duration_seconds=1320, expected_language="en")
    assert result.word_count < 20
    assert result.status in {"poor", "failed"}


def test_out_of_order_timestamps_are_penalized():
    segs = [
        TimedSegment(start_seconds=0, end_seconds=3, duration_seconds=3, text="the company began"),
        TimedSegment(start_seconds=12, end_seconds=15, duration_seconds=3, text="the market grew"),
        TimedSegment(start_seconds=4, end_seconds=7, duration_seconds=3, text="investors noticed"),
        TimedSegment(start_seconds=98, end_seconds=100, duration_seconds=3, text="then it collapsed"),
        TimedSegment(start_seconds=22, end_seconds=25, duration_seconds=3, text="and that is why"),
    ]
    result = score_transcript(segs, video_duration_seconds=120, expected_language="en")
    assert result.details["timestamp_score"] < 1.0


def test_duplicated_segments_are_flagged():
    segs = [
        TimedSegment(start_seconds=0, end_seconds=3, duration_seconds=3, text="The company began in 1998"),
        TimedSegment(start_seconds=3, end_seconds=6, duration_seconds=3, text="The company began in 1998"),
        TimedSegment(start_seconds=6, end_seconds=9, duration_seconds=3, text="The company began in 1998"),
        TimedSegment(start_seconds=9, end_seconds=12, duration_seconds=3, text="Then everything changed overnight"),
    ]
    result = score_transcript(segs, video_duration_seconds=20, expected_language="en")
    assert result.details["duplicate_ratio"] > 0.4


def test_language_mismatch_is_flagged_not_auto_rejected():
    segs = [
        TimedSegment(
            start_seconds=i * 4,
            end_seconds=i * 4 + 4,
            duration_seconds=4,
            text="El mercado de la empresa es muy grande y la gente no lo entiende todavia",
        )
        for i in range(40)
    ]
    result = score_transcript(segs, video_duration_seconds=160, expected_language="en")
    assert result.details["language_mismatch"] is True
    assert result.status != "unavailable"


def test_empty_is_unavailable():
    result = score_transcript([], video_duration_seconds=1200, expected_language="en")
    assert result.status == "unavailable"
    assert result.score == 0
