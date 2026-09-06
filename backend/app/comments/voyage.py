from __future__ import annotations

from typing import Any, Protocol

import httpx

from app.comments.demand import VECTOR_DIM
from app.config import Settings, get_settings
from app.logging import get_logger

log = get_logger("comments.voyage")

BATCH = 128


class VoyageError(Exception):
    pass


class VoyageEmbedder(Protocol):
    def embed(self, texts: list[str], *, model: str) -> tuple[list[list[float]], int]:
        ...


class VoyageClient:
    def __init__(self, api_key: str | None = None, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.api_key = api_key if api_key is not None else self.settings.voyage_api_key
        self._http = httpx.Client(timeout=60.0)

    def close(self) -> None:
        self._http.close()

    def embed(self, texts: list[str], *, model: str) -> tuple[list[list[float]], int]:
        if not texts:
            return [], 0
        if not self.api_key:
            raise VoyageError("VOYAGE_API_KEY is not set")
        vectors: list[list[float]] = []
        tokens = 0
        for i in range(0, len(texts), BATCH):
            chunk = texts[i : i + BATCH]
            response = self._http.post(
                "https://api.voyageai.com/v1/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "content-type": "application/json",
                },
                json={"input": chunk, "model": model, "input_type": "document"},
            )
            if response.status_code >= 400:
                raise VoyageError(f"Voyage HTTP {response.status_code}: {response.text[:400]}")
            data: dict[str, Any] = response.json()
            by_index = {int(row["index"]): row["embedding"] for row in data.get("data") or []}
            for j in range(len(chunk)):
                vec = by_index.get(j)
                if not vec:
                    raise VoyageError("Voyage response missing embedding")
                if len(vec) != VECTOR_DIM:
                    raise VoyageError(f"Unexpected Voyage dimension {len(vec)}")
                vectors.append([float(x) for x in vec])
            usage = data.get("usage") or {}
            tokens += int(usage.get("total_tokens") or 0)
        return vectors, tokens
