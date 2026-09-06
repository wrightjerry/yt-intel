from __future__ import annotations

from dataclasses import dataclass, field


PARSER_VERSION = "transcript_v1"


@dataclass(frozen=True)
class TimedSegment:
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    text: str


@dataclass
class NormalizedTranscript:
    video_id: str | None
    language: str | None
    is_auto_generated: bool | None
    transcript_type: str | None
    segments: list[TimedSegment]
    full_text: str | None = None
    keywords: list[str] | None = None
    categories: list[str] | None = None
    success: bool = True
    error_message: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class QualityResult:
    score: float
    status: str
    word_count: int
    segment_count: int
    coverage_ratio: float | None
    details: dict
