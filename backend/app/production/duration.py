"""Narrator WPM → word targets and duration reports for Phase 8B."""

from __future__ import annotations

from typing import Any


def target_words(minutes: float, wpm: float) -> int:
    minutes = max(0.0, float(minutes))
    wpm = max(1.0, float(wpm))
    return int(round(minutes * wpm))


def estimate_minutes(word_count: int, wpm: float) -> float:
    wpm = max(1.0, float(wpm))
    return max(0.0, float(word_count) / wpm)


def estimate_seconds(word_count: int, wpm: float) -> int:
    return int(round(estimate_minutes(word_count, wpm) * 60.0))


def duration_report(
    *,
    word_count: int,
    narrator_wpm: float,
    target_minutes: float,
    duration_min_minutes: float = 11.0,
    duration_max_minutes: float = 20.0,
    shorter_runtime_justified: bool = False,
    shorter_rationale: str | None = None,
) -> dict[str, Any]:
    """Build a structured duration check for UI + pipeline_report."""
    estimated = estimate_minutes(word_count, narrator_wpm)
    target_wc = target_words(target_minutes, narrator_wpm)
    flags: list[str] = []

    if estimated < float(duration_min_minutes):
        if shorter_runtime_justified:
            flags.append("SHORTER_RUNTIME_JUSTIFIED")
        else:
            flags.append("UNDER_TARGET")
    elif estimated > float(duration_max_minutes):
        flags.append("OVER_TARGET")
    else:
        flags.append("WITHIN_RANGE")

    return {
        "word_count": int(word_count),
        "narrator_wpm": float(narrator_wpm),
        "target_minutes": float(target_minutes),
        "target_words": target_wc,
        "estimated_minutes": round(estimated, 2),
        "estimated_seconds": estimate_seconds(word_count, narrator_wpm),
        "duration_min_minutes": float(duration_min_minutes),
        "duration_max_minutes": float(duration_max_minutes),
        "difference_minutes": round(estimated - float(target_minutes), 2),
        "flags": flags,
        "shorter_rationale": shorter_rationale,
    }
