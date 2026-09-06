from datetime import datetime, timezone
from types import SimpleNamespace

from app.transcripts.enqueue import sort_videos_for_fetch


def _v(vid: str, day: int, rel: float | None = None):
    return SimpleNamespace(
        id=vid,
        published_at=datetime(2024, 1, day, tzinfo=timezone.utc),
        relative=rel,
    )


def test_latest_puts_newest_first():
    videos = [_v("old", 1), _v("new", 20), _v("mid", 10)]
    ordered = sort_videos_for_fetch(videos, pick="latest", relative_by_id={})
    assert [v.id for v in ordered] == ["new", "mid", "old"]


def test_oldest_puts_first_uploads_first():
    videos = [_v("old", 1), _v("new", 20), _v("mid", 10)]
    ordered = sort_videos_for_fetch(videos, pick="oldest", relative_by_id={})
    assert [v.id for v in ordered] == ["old", "mid", "new"]


def test_relevance_puts_highest_relative_performance_first():
    videos = [_v("a", 1), _v("b", 2), _v("c", 3)]
    ordered = sort_videos_for_fetch(
        videos,
        pick="relevance",
        relative_by_id={"a": 0.4, "b": 3.2, "c": 1.1},
    )
    assert [v.id for v in ordered] == ["b", "c", "a"]


def test_unknown_pick_defaults_to_latest():
    videos = [_v("old", 1), _v("new", 20)]
    ordered = sort_videos_for_fetch(videos, pick="nope", relative_by_id={})
    assert [v.id for v in ordered] == ["new", "old"]
