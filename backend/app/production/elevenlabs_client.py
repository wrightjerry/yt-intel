"""ElevenLabs TTS client for Phase 8C."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.logging import get_logger

log = get_logger("production.elevenlabs")

_MAX_RETRIES = 5


class ElevenLabsError(Exception):
    pass


def friendly_elevenlabs_error(status_code: int, body: str) -> str:
    """Map raw ElevenLabs HTTP errors to short UI-safe messages."""
    text = (body or "").lower()
    code = ""
    try:
        parsed = json.loads(body)
        detail = parsed.get("detail") if isinstance(parsed, dict) else None
        if isinstance(detail, dict):
            code = str(detail.get("code") or detail.get("type") or "").lower()
            text = f"{text} {detail.get('message') or ''}".lower()
    except (json.JSONDecodeError, TypeError, AttributeError):
        pass

    if status_code == 401:
        return "ElevenLabs API key is invalid. Check ELEVENLABS_API_KEY in .env."
    if status_code == 403:
        return "ElevenLabs denied access. Check API key permissions for Text to Speech."
    if status_code == 404:
        return "ElevenLabs voice not found. Check ELEVENLABS_VOICE_ID in .env."
    if status_code == 429:
        return "ElevenLabs rate limit hit. Wait a moment, then retry Generate Voice."
    if status_code == 402 or code in {"paid_plan_required", "payment_required", "quota_exceeded"}:
        if "library" in text or "paid_plan_required" in code or "free users" in text:
            return (
                "This voice requires a paid ElevenLabs plan for API generation. "
                "Upgrade your ElevenLabs plan, then retry."
            )
        return (
            "ElevenLabs requires a paid plan or more credits for this request. "
            "Upgrade or top up your ElevenLabs account, then retry."
        )
    if status_code >= 500:
        return "ElevenLabs is temporarily unavailable. Retry Generate Voice in a minute."
    return f"Voice generation failed (ElevenLabs HTTP {status_code})."


class ElevenLabsClient:
    def __init__(self, api_key: str | None = None, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.api_key = api_key if api_key is not None else self.settings.elevenlabs_api_key
        self._http = httpx.Client(timeout=180.0)

    def close(self) -> None:
        self._http.close()

    def synthesize(
        self,
        *,
        text: str,
        voice_id: str,
        model_id: str,
        previous_request_ids: list[str] | None = None,
    ) -> tuple[bytes, str | None]:
        if not self.api_key:
            raise ElevenLabsError("ELEVENLABS_API_KEY is not set")
        if not voice_id:
            raise ElevenLabsError("ELEVENLABS_VOICE_ID is not set")
        if not (text or "").strip():
            raise ElevenLabsError("Empty narration text")

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        payload: dict[str, Any] = {
            "text": text.strip(),
            "model_id": model_id,
        }
        if previous_request_ids:
            payload["previous_request_ids"] = previous_request_ids[-3:]

        headers = {
            "xi-api-key": self.api_key,
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
        }
        last = ""
        for attempt in range(_MAX_RETRIES):
            response = self._http.post(url, headers=headers, json=payload)
            if response.status_code == 429:
                last = response.text[:300]
                wait = min(2.0 * (2**attempt), 30.0)
                log.warning("elevenlabs_rate_limited", attempt=attempt + 1, wait_seconds=wait)
                time.sleep(wait)
                continue
            if response.status_code >= 400:
                log.warning(
                    "elevenlabs_http_error",
                    status=response.status_code,
                    body=response.text[:400],
                )
                raise ElevenLabsError(friendly_elevenlabs_error(response.status_code, response.text))
            request_id = response.headers.get("request-id") or response.headers.get("x-request-id")
            return response.content, request_id
        raise ElevenLabsError(
            friendly_elevenlabs_error(429, last)
            if last
            else "ElevenLabs rate limit hit. Wait a moment, then retry Generate Voice."
        )


def estimate_duration_ms(text: str, *, fallback_seconds: int | None = None) -> int:
    """Estimate narration length (~150 wpm) when we don't probe the MP3."""
    words = len((text or "").split())
    from_words = int(words / 2.5 * 1000) if words else 0
    from_beat = int((fallback_seconds or 0) * 1000)
    return max(1000, from_words or from_beat or 1000)
