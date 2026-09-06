from __future__ import annotations

from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings
from app.logging import get_logger

log = get_logger("comments.claude")


class ClaudeError(Exception):
    pass


class ClaudeCompleter(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


class ClaudeClient:
    def __init__(self, api_key: str | None = None, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.api_key = api_key if api_key is not None else self.settings.anthropic_api_key
        self._http = httpx.Client(timeout=120.0)

    def close(self) -> None:
        self._http.close()

    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        if not self.api_key:
            raise ClaudeError("ANTHROPIC_API_KEY is not set")
        response = self._http.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 16384,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
        )
        if response.status_code >= 400:
            raise ClaudeError(f"Claude HTTP {response.status_code}: {response.text[:400]}")
        data: dict[str, Any] = response.json()
        parts = data.get("content") or []
        text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict))
        usage = data.get("usage") or {}
        return text, {
            "input_tokens": int(usage.get("input_tokens") or 0),
            "output_tokens": int(usage.get("output_tokens") or 0),
        }
