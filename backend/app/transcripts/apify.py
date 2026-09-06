from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import timedelta

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings
from app.logging import get_logger
from app.transcripts.provider import ProviderResult

log = get_logger("transcripts.apify")

# Actor list price (pay-per-event). Used only when the run object has no usageTotalUsd.
_START_USD = 0.00001
_PER_VIDEO_USD = 0.00001
_PER_ITEM_USD = 0.00001

UNAVAILABLE_MARKERS = (
    "no transcript",
    "transcriptsdisabled",
    "subtitles are disabled",
    "could not retrieve a transcript",
    "transcript is disabled",
    "no captions",
)


class ApifyTranscriptError(Exception):
    pass


def youtube_watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def build_run_input(video_id: str) -> dict:
    """Input for the configured Actor. Actor id itself is never hardcoded here."""
    return {
        "youtube_url": youtube_watch_url(video_id),
        "languages": ["en"],
        "transcript_type": "any",
        "output_formats": [],
        "preserve_formatting": False,
        "list_only": False,
        "include_metadata": True,
    }


def _run_attr(run, *names):
    if run is None:
        return None
    for name in names:
        if isinstance(run, dict) and name in run:
            return run[name]
        if hasattr(run, name):
            return getattr(run, name)
    return None


def estimate_cost(*, successful: int, items: int) -> float:
    return round(_START_USD + successful * _PER_VIDEO_USD + items * _PER_ITEM_USD, 8)


def looks_unavailable(item: dict) -> bool:
    if item.get("success") is True:
        return False
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("error_message", "error", "error_type", "message")
    ).lower()
    return any(marker in blob for marker in UNAVAILABLE_MARKERS)


class ApifyTranscriptProvider:
    def __init__(self, settings: Settings | None = None, client=None) -> None:
        self.settings = settings or get_settings()
        self._client = client

    def _client_or_raise(self):
        if self._client is not None:
            return self._client
        token = self.settings.apify_api_token
        actor = self.settings.apify_transcript_actor_id
        if not token:
            raise ApifyTranscriptError("APIFY_API_TOKEN is not set")
        if not actor:
            raise ApifyTranscriptError("APIFY_TRANSCRIPT_ACTOR_ID is not set")
        from apify_client import ApifyClient

        self._client = ApifyClient(token)
        return self._client

    def get_transcript(self, video_id: str) -> ProviderResult:
        return self._run([video_id])[0]

    def get_transcripts(self, video_ids: Sequence[str]) -> list[ProviderResult]:
        # Per-video isolation: one Actor call per id so video 37 cannot stop 38–200.
        return [self.get_transcript(vid) for vid in video_ids]

    def _run(self, video_ids: Sequence[str]) -> list[ProviderResult]:
        if len(video_ids) != 1:
            return [self.get_transcript(vid) for vid in video_ids]
        video_id = video_ids[0]
        actor_id = self.settings.apify_transcript_actor_id
        client = self._client_or_raise()
        run_input = build_run_input(video_id)
        started = time.monotonic()

        @retry(
            reraise=True,
            stop=stop_after_attempt(self.settings.apify_transcript_max_retries),
            wait=wait_exponential(multiplier=1, min=1, max=20),
            retry=retry_if_exception_type(Exception),
        )
        def _call():
            return client.actor(actor_id).call(
                run_input=run_input,
                wait_duration=timedelta(seconds=self.settings.apify_transcript_timeout),
                logger=None,
            )

        run = _call()
        runtime = time.monotonic() - started
        dataset_id = _run_attr(run, "default_dataset_id", "defaultDatasetId")
        items: list[dict] = []
        if dataset_id:
            for item in client.dataset(dataset_id).iterate_items():
                items.append(item)

        success_n = sum(1 for it in items if it.get("success") is True)
        fail_n = max(len(items) - success_n, 0) if items else 1
        cost = _run_attr(run, "usage_total_usd", "usageTotalUsd")
        if cost is None:
            cost = estimate_cost(successful=success_n, items=len(items) or 1)

        log.info(
            "apify_transcript_run",
            actor_id=actor_id,
            video_id=video_id,
            item_count=len(items),
            run_id=_run_attr(run, "id"),
            runtime_seconds=round(runtime, 2),
        )
        return [
            ProviderResult(
                video_id=video_id,
                items=items,
                run_id=_run_attr(run, "id"),
                runtime_seconds=runtime,
                estimated_cost_usd=float(cost) if cost is not None else None,
                videos_requested=1,
                videos_successful=success_n,
                videos_failed=fail_n if not success_n else 0,
                extra={"dataset_id": dataset_id, "status": str(_run_attr(run, "status") or "")},
            )
        ]
