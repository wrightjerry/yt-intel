from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Sequence


@dataclass
class ProviderResult:
    video_id: str
    items: list[dict]
    run_id: str | None = None
    runtime_seconds: float | None = None
    estimated_cost_usd: float | None = None
    videos_requested: int = 1
    videos_successful: int = 0
    videos_failed: int = 0
    extra: dict = field(default_factory=dict)


class TranscriptProvider(Protocol):
    """Application code talks only to this interface."""

    def get_transcript(self, video_id: str) -> ProviderResult: ...

    def get_transcripts(self, video_ids: Sequence[str]) -> list[ProviderResult]: ...
