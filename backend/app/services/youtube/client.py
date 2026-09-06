from __future__ import annotations

from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.config import Settings, get_settings
from app.logging import get_logger

log = get_logger("youtube.client")

YOUTUBE_BASE = "https://www.googleapis.com/youtube/v3"

QUOTA_COST = {
    "channels.list": 1,
    "playlistItems.list": 1,
    "videos.list": 1,
    "search.list": 100,
    "commentThreads.list": 1,
    "comments.list": 1,
}


class YouTubeAPIError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, reason: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason


class QuotaExceeded(YouTubeAPIError):
    pass


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, QuotaExceeded):
        return False
    if isinstance(exc, YouTubeAPIError) and exc.status_code in {429, 500, 503}:
        return True
    if isinstance(exc, httpx.TimeoutException | httpx.TransportError):
        return True
    return False


class YouTubeClient:
    def __init__(self, api_key: str | None = None, settings: Settings | None = None, client: httpx.Client | None = None):
        self.settings = settings or get_settings()
        self.api_key = api_key if api_key is not None else self.settings.youtube_api_key
        timeout = httpx.Timeout(
            connect=self.settings.youtube_timeout_connect,
            read=self.settings.youtube_timeout_read,
            write=30.0,
            pool=30.0,
        )
        self._owns_client = client is None
        self._http = client or httpx.Client(timeout=timeout)
        self.calls: list[dict[str, Any]] = []

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> YouTubeClient:
        return self
    def __exit__(self, *args: object) -> None:
        self.close()

    def _request(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise YouTubeAPIError("YOUTUBE_API_KEY is not set")

        query = {**params, "key": self.api_key}
        url = f"{YOUTUBE_BASE}/{endpoint.split('.')[0]}"

        @retry(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(self.settings.youtube_max_retries),
            wait=wait_exponential(multiplier=1, min=1, max=30),
            reraise=True,
        )
        def _do() -> dict[str, Any]:
            response = self._http.get(url, params=query)
            cost = QUOTA_COST.get(endpoint, 1)
            record = {
                "endpoint": endpoint,
                "quota_units": cost,
                "status_code": response.status_code,
                "ok": response.is_success,
            }
            self.calls.append(record)

            if response.status_code == 403:
                body = {}
                try:
                    body = response.json()
                except Exception:
                    pass
                reason = ""
                try:
                    reason = body["error"]["errors"][0]["reason"]
                except Exception:
                    reason = str(body.get("error", {}).get("message", "forbidden"))
                if reason in {"quotaExceeded", "dailyLimitExceeded"}:
                    raise QuotaExceeded(
                        f"YouTube quota exceeded on {endpoint}",
                        status_code=403,
                        reason=reason,
                    )
                raise YouTubeAPIError(
                    f"YouTube 403 on {endpoint}: {reason}",
                    status_code=403,
                    reason=reason,
                )

            if response.status_code in {429, 500, 503}:
                raise YouTubeAPIError(
                    f"YouTube {response.status_code} on {endpoint}",
                    status_code=response.status_code,
                )

            if response.status_code >= 400:
                raise YouTubeAPIError(
                    f"YouTube {response.status_code} on {endpoint}: {response.text[:300]}",
                    status_code=response.status_code,
                )
            return response.json()

        return _do()

    def channels_list(self, **params: Any) -> dict[str, Any]:
        return self._request("channels.list", params)

    def playlist_items_list(self, **params: Any) -> dict[str, Any]:
        return self._request("playlistItems.list", params)

    def videos_list(self, **params: Any) -> dict[str, Any]:
        return self._request("videos.list", params)

    def search_list(self, **params: Any) -> dict[str, Any]:
        return self._request("search.list", params)

    def comment_threads_list(self, **params: Any) -> dict[str, Any]:
        return self._request("commentThreads.list", params)

    def comments_list(self, **params: Any) -> dict[str, Any]:
        return self._request("comments.list", params)
