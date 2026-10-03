"""OpenAI JSON completer for Phase 8 production."""

from __future__ import annotations

import json
import time
from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings
from app.logging import get_logger

log = get_logger("production.openai")

_MAX_RETRIES = 5


class OpenAIError(Exception):
    pass


class OpenAICompleter(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


class OpenAIClient:
    def __init__(self, api_key: str | None = None, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.api_key = api_key if api_key is not None else self.settings.openai_api_key
        self._http = httpx.Client(timeout=180.0)

    def close(self) -> None:
        self._http.close()

    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        if not self.api_key:
            raise OpenAIError("OPENAI_API_KEY is not set")
        payload = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        last_text = ""
        for attempt in range(_MAX_RETRIES):
            response = self._http.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            if response.status_code == 429:
                last_text = response.text[:400]
                retry_after = response.headers.get("retry-after")
                try:
                    wait = float(retry_after) if retry_after else min(2.0 * (2**attempt), 30.0)
                except ValueError:
                    wait = min(2.0 * (2**attempt), 30.0)
                wait = max(wait, 2.0)
                log.warning(
                    "openai_rate_limited",
                    attempt=attempt + 1,
                    wait_seconds=wait,
                )
                time.sleep(wait)
                continue
            if response.status_code >= 400:
                raise OpenAIError(f"OpenAI HTTP {response.status_code}: {response.text[:400]}")
            data: dict[str, Any] = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise OpenAIError("OpenAI returned no choices")
            message = choices[0].get("message") or {}
            text = message.get("content") or ""
            usage = data.get("usage") or {}
            return text, {
                "input_tokens": int(usage.get("prompt_tokens") or 0),
                "output_tokens": int(usage.get("completion_tokens") or 0),
            }
        raise OpenAIError(f"OpenAI HTTP 429 after {_MAX_RETRIES} retries: {last_text}")


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output; strip markdown fences if present."""
    raw = (text or "").strip()
    if not raw:
        return {}
    # Models (esp. Claude) often wrap JSON in ```json ... ```
    if raw.startswith("```"):
        lines = raw.splitlines()
        # drop opening fence
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        # drop closing fence
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    # Fallback: extract outermost object
    if raw and not raw.startswith("{"):
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            raw = raw[start : end + 1]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise OpenAIError(f"Model returned non-JSON: {raw[:200]}") from exc
    if not isinstance(data, dict):
        raise OpenAIError("JSON root must be an object")
    return data
