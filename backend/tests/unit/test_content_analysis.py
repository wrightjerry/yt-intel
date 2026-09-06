from __future__ import annotations

from types import SimpleNamespace

from app.content.analysis import chunk_segments, is_eligible_transcript, pick_cohort15, source_hash


def test_source_hash_stable_for_same_text():
    a = source_hash(full_text="Hello world")
    b = source_hash(full_text="Hello world")
    c = source_hash(full_text="Hello world!")
    assert a == b
    assert a != c


def test_source_hash_changes_with_version():
    a = source_hash(full_text="x", analysis_version="content_v1")
    b = source_hash(full_text="x", analysis_version="content_v2")
    assert a != b


def test_eligible_quality_gate():
    assert is_eligible_transcript("excellent")
    assert is_eligible_transcript("good")
    assert is_eligible_transcript("usable")
    assert not is_eligible_transcript("poor")
    assert not is_eligible_transcript(None)


def test_chunk_segments_groups_by_size():
    segs = [
        SimpleNamespace(segment_index=i, start_seconds=float(i), end_seconds=float(i) + 1, text=("word " * 50))
        for i in range(40)
    ]
    chunks = chunk_segments(segs, target_chars=500, max_chars=800)
    assert len(chunks) >= 2
    assert chunks[0]["chunk_index"] == 0
    assert chunks[0]["start_seconds"] == 0.0
    assert chunks[-1]["end_seconds"] >= chunks[0]["end_seconds"]
    assert all(c["token_estimate"] >= 1 for c in chunks)


def test_pick_cohort15_balances_buckets():
    rows = []
    for i in range(8):
        rows.append({"id": f"o{i}", "performance_bucket": "breakout", "relative_performance": 5 - i * 0.1})
    for i in range(8):
        rows.append({"id": f"n{i}", "performance_bucket": "normal", "relative_performance": 1.1 - i * 0.01})
    for i in range(8):
        rows.append({"id": f"u{i}", "performance_bucket": "underperformer", "relative_performance": 0.5 - i * 0.01})
    ids = pick_cohort15(rows, per_bucket=5)
    assert len(ids) == 15
    assert sum(1 for x in ids if x.startswith("o")) == 5
    assert sum(1 for x in ids if x.startswith("n")) == 5
    assert sum(1 for x in ids if x.startswith("u")) == 5
