from __future__ import annotations

import re

from app.transcripts.types import TimedSegment

_TAG = re.compile(
    r"\[(?:music|applause|laughter|inaudible|silence|cheers|cheering|singing)\]",
    re.IGNORECASE,
)
_WS = re.compile(r"\s+")


def clean_segment_text(text: str | None) -> str:
    if not text:
        return ""
    cleaned = _TAG.sub(" ", text)
    cleaned = cleaned.replace("\xa0", " ")
    cleaned = _WS.sub(" ", cleaned).strip()
    return cleaned


def clean_segments(segments: list[TimedSegment]) -> list[TimedSegment]:
    out: list[TimedSegment] = []
    for seg in segments:
        text = clean_segment_text(seg.text)
        if not text:
            continue
        out.append(
            TimedSegment(
                start_seconds=seg.start_seconds,
                end_seconds=seg.end_seconds,
                duration_seconds=seg.duration_seconds,
                text=text,
            )
        )
    return out
