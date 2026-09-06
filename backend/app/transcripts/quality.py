from __future__ import annotations

import re

from app.transcripts.types import QualityResult, TimedSegment

_WORD = re.compile(r"[A-Za-zÀ-ÿ0-9']+")

_EN_MARKERS = {
    "the", "and", "of", "to", "a", "in", "is", "that", "for", "it", "with", "as", "was", "on",
    "company", "this", "was", "not", "are", "be", "by", "from",
}
_ES_MARKERS = {"el", "la", "de", "que", "y", "en", "los", "las", "un", "una", "es", "por", "con", "del"}

SPEAKING_WPM = 140.0

WEIGHTS = {
    "coverage": 0.40,
    "timestamps": 0.20,
    "word_count": 0.15,
    "duplicates": 0.10,
    "language": 0.10,
    "integrity": 0.05,
}


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _status_for_score(score: float) -> str:
    if score >= 85:
        return "excellent"
    if score >= 70:
        return "good"
    if score >= 55:
        return "usable"
    if score >= 30:
        return "poor"
    return "failed"


def _coverage(segments: list[TimedSegment], duration: int | None) -> tuple[float, float | None]:
    if not segments or not duration or duration <= 0:
        return (0.5 if segments else 0.0, None if not duration else 0.0)
    last = max(seg.end_seconds for seg in segments)
    ratio = min(last / duration, 1.0)
    if ratio >= 0.95:
        score = 1.0
    elif ratio >= 0.70:
        score = 0.5 + (ratio - 0.70) / 0.25 * 0.5
    else:
        score = max(ratio / 0.70, 0.0) * 0.5
    return score, ratio


def _timestamp_score(segments: list[TimedSegment]) -> float:
    if len(segments) < 2:
        return 1.0 if segments else 0.0
    out_of_order = 0
    prev = segments[0].start_seconds
    for seg in segments[1:]:
        if seg.start_seconds + 1e-6 < prev:
            out_of_order += 1
        prev = seg.start_seconds
    return max(0.0, 1.0 - (out_of_order / (len(segments) - 1)))


def _word_count_score(word_count: int, duration: int | None) -> float:
    if not duration or duration <= 0:
        return 0.7 if word_count > 20 else 0.2
    expected = (duration / 60.0) * SPEAKING_WPM
    if expected <= 0:
        return 0.0
    ratio = word_count / expected
    if ratio >= 0.40:
        return 1.0
    if ratio >= 0.20:
        return (ratio - 0.20) / 0.20
    return min(ratio / 0.20, 1.0) * 0.25


def _duplicate_stats(segments: list[TimedSegment]) -> tuple[float, float]:
    if len(segments) < 2:
        return 1.0, 0.0
    dups = 0
    for a, b in zip(segments, segments[1:]):
        if a.text.strip().lower() == b.text.strip().lower():
            dups += 1
    ratio = dups / (len(segments) - 1)
    return max(0.0, 1.0 - min(ratio * 2.0, 1.0)), ratio


def _integrity(segments: list[TimedSegment]) -> float:
    if not segments:
        return 0.0
    good = 0
    for seg in segments:
        if seg.text.strip() and seg.start_seconds >= 0 and seg.end_seconds >= seg.start_seconds:
            good += 1
    return good / len(segments)


def _language_score(full_text: str, expected: str | None) -> tuple[float, bool]:
    if not expected:
        return 1.0, False
    expected = expected.lower()[:2]
    tokens = set(_words(full_text)[:400])
    if not tokens:
        return 0.5, False
    en_hits = len(tokens & _EN_MARKERS)
    es_hits = len(tokens & _ES_MARKERS)
    looks_en = en_hits >= 3 and en_hits >= es_hits
    looks_es = es_hits >= 3 and es_hits > en_hits
    if expected == "en" and looks_es and not looks_en:
        return 0.4, True
    if expected == "es" and looks_en and not looks_es:
        return 0.4, True
    if expected == "en" and looks_en:
        return 1.0, False
    return 0.8, False


def score_transcript(
    segments: list[TimedSegment],
    *,
    video_duration_seconds: int | None,
    expected_language: str | None,
) -> QualityResult:
    if not segments:
        return QualityResult(
            score=0,
            status="unavailable",
            word_count=0,
            segment_count=0,
            coverage_ratio=None,
            details={},
        )

    full_text = " ".join(s.text for s in segments)
    word_count = len(_words(full_text))
    coverage_score, coverage_ratio = _coverage(segments, video_duration_seconds)
    ts_score = _timestamp_score(segments)
    wc_score = _word_count_score(word_count, video_duration_seconds)
    dup_score, dup_ratio = _duplicate_stats(segments)
    lang_score, mismatch = _language_score(full_text, expected_language)
    integrity = _integrity(segments)

    score = 100.0 * (
        WEIGHTS["coverage"] * coverage_score
        + WEIGHTS["timestamps"] * ts_score
        + WEIGHTS["word_count"] * wc_score
        + WEIGHTS["duplicates"] * dup_score
        + WEIGHTS["language"] * lang_score
        + WEIGHTS["integrity"] * integrity
    )
    score = round(max(0.0, min(score, 100.0)), 1)
    status = _status_for_score(score)
    if coverage_ratio is not None and coverage_ratio < 0.35 and status in {"excellent", "good", "usable"}:
        status = "poor"
    if word_count < 20 and (video_duration_seconds or 0) >= 600:
        status = "poor" if score >= 30 else "failed"

    return QualityResult(
        score=score,
        status=status,
        word_count=word_count,
        segment_count=len(segments),
        coverage_ratio=coverage_ratio,
        details={
            "coverage_score": coverage_score,
            "timestamp_score": ts_score,
            "word_count_score": wc_score,
            "duplicate_score": dup_score,
            "duplicate_ratio": dup_ratio,
            "language_score": lang_score,
            "language_mismatch": mismatch,
            "integrity_score": integrity,
        },
    )
