"""Unit tests for Phase 8B beat normalization."""

from app.production.script import normalize_beat, normalize_thumbs, normalize_titles


def test_normalize_beat_keeps_valid_claim_ids():
    out = normalize_beat(
        {
            "narration": "Tulip mania was an early bubble.",
            "claim_ids": ["a", "missing"],
            "beat_role": "evidence",
            "approx_seconds": 20,
        },
        usable_claim_ids={"a"},
        index=0,
    )
    assert out is not None
    assert out["claim_ids"] == ["a"]
    assert out["beat_role"] == "evidence"


def test_normalize_beat_without_claims_becomes_transition():
    out = normalize_beat(
        {
            "narration": "Meanwhile, across the North Sea…",
            "claim_ids": ["bogus"],
            "beat_role": "evidence",
        },
        usable_claim_ids={"real"},
        index=1,
    )
    assert out is not None
    assert out["claim_ids"] == []
    assert out["beat_role"] == "transition"


def test_normalize_titles_and_thumbs():
    titles = normalize_titles(["One", {"title": "Two", "rationale": "why"}])
    assert len(titles) == 2
    thumbs = normalize_thumbs([{"concept": "Split screen tulip/crypto", "mood": "tense"}])
    assert thumbs[0]["concept"].startswith("Split")
