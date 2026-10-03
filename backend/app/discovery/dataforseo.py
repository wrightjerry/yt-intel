"""DataForSEO HTTP client — News SERP, Google Trends, optional search volume."""

from __future__ import annotations

import base64
import re
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.discovery.constants import (
    DATAFORSEO_BASE,
    DATAFORSEO_NEWS_PATH,
    DATAFORSEO_ORGANIC_PATH,
    DATAFORSEO_SEARCH_VOLUME_PATH,
    DATAFORSEO_TRENDS_PATH,
    DISCOVERY_LANGUAGE_CODE,
    DISCOVERY_LOCATION_CODE,
)
from app.logging import get_logger

log = get_logger("discovery.dataforseo")


class DataForSEOError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class DataForSEOUnavailable(DataForSEOError):
    """Credentials missing — discovery should skip this provider cleanly."""


def dataforseo_configured(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.dataforseo_login.strip() and settings.dataforseo_password.strip())


class DataForSEOClient:
    def __init__(
        self,
        *,
        login: str | None = None,
        password: str | None = None,
        settings: Settings | None = None,
        client: httpx.Client | None = None,
    ):
        self.settings = settings or get_settings()
        self.login = (login if login is not None else self.settings.dataforseo_login).strip()
        self.password = (
            password if password is not None else self.settings.dataforseo_password
        ).strip()
        self._owns_client = client is None
        self._http = client or httpx.Client(timeout=httpx.Timeout(60.0))
        self.calls: list[dict[str, Any]] = []

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> DataForSEOClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _auth_header(self) -> str:
        if not self.login or not self.password:
            raise DataForSEOUnavailable("DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD are not set")
        token = base64.b64encode(f"{self.login}:{self.password}".encode("utf-8")).decode("ascii")
        return f"Basic {token}"

    def _post(self, path: str, payload: list[dict[str, Any]]) -> dict[str, Any]:
        url = f"{DATAFORSEO_BASE}{path}"
        headers = {
            "Authorization": self._auth_header(),
            "Content-Type": "application/json",
        }
        response = self._http.post(url, headers=headers, json=payload)
        record = {
            "endpoint": path,
            "status_code": response.status_code,
            "ok": response.is_success,
        }
        self.calls.append(record)
        if response.status_code >= 400:
            raise DataForSEOError(
                f"DataForSEO {response.status_code} on {path}: {response.text[:300]}",
                status_code=response.status_code,
            )
        data = response.json()
        if int(data.get("status_code") or 0) != 20000:
            raise DataForSEOError(
                f"DataForSEO API error on {path}: {data.get('status_message')}",
                status_code=int(data.get("status_code") or 0) or None,
            )
        tasks = data.get("tasks") or []
        if tasks:
            task = tasks[0]
            if int(task.get("status_code") or 0) != 20000:
                raise DataForSEOError(
                    f"DataForSEO task error on {path}: {task.get('status_message')}",
                    status_code=int(task.get("status_code") or 0) or None,
                )
        return data

    def google_news(
        self,
        keyword: str,
        *,
        depth: int = 10,
        location_code: int = DISCOVERY_LOCATION_CODE,
        language_code: str = DISCOVERY_LANGUAGE_CODE,
    ) -> list[dict[str, Any]]:
        data = self._post(
            DATAFORSEO_NEWS_PATH,
            [
                {
                    "keyword": keyword,
                    "location_code": location_code,
                    "language_code": language_code,
                    "depth": depth,
                }
            ],
        )
        return _news_items_from_response(data)

    def google_organic(
        self,
        keyword: str,
        *,
        depth: int = 10,
        location_code: int = DISCOVERY_LOCATION_CODE,
        language_code: str = DISCOVERY_LANGUAGE_CODE,
    ) -> list[dict[str, Any]]:
        data = self._post(
            DATAFORSEO_ORGANIC_PATH,
            [
                {
                    "keyword": keyword,
                    "location_code": location_code,
                    "language_code": language_code,
                    "depth": depth,
                }
            ],
        )
        return _organic_items_from_response(data)

    def google_trends(
        self,
        keywords: list[str],
        *,
        location_code: int = DISCOVERY_LOCATION_CODE,
        language_code: str = DISCOVERY_LANGUAGE_CODE,
        time_range: str = "past_7_days",
    ) -> dict[str, Any]:
        kw = [k.strip() for k in keywords if k and k.strip()][:5]
        if not kw:
            return {"keywords": [], "items": []}
        data = self._post(
            DATAFORSEO_TRENDS_PATH,
            [
                {
                    "keywords": kw,
                    "location_code": location_code,
                    "language_code": language_code,
                    "type": "web",
                    "time_range": time_range,
                    "item_types": [
                        "google_trends_graph",
                        "google_trends_queries_list",
                        "google_trends_topics_list",
                    ],
                }
            ],
        )
        return _trends_from_response(data, keywords=kw)

    def search_volume(
        self,
        keywords: list[str],
        *,
        location_code: int = DISCOVERY_LOCATION_CODE,
        language_code: str = DISCOVERY_LANGUAGE_CODE,
    ) -> list[dict[str, Any]]:
        kw = [_sanitize_ads_keyword(k) for k in keywords]
        kw = [k for k in kw if k][:20]
        if not kw:
            return []
        data = self._post(
            DATAFORSEO_SEARCH_VOLUME_PATH,
            [
                {
                    "keywords": kw,
                    "location_code": location_code,
                    "language_code": language_code,
                }
            ],
        )
        return _search_volume_from_response(data)


def _sanitize_ads_keyword(raw: str | None) -> str | None:
    """Google Ads search-volume limits: ≤80 chars, ≤10 words, no odd symbols."""
    if not raw:
        return None
    # Keep letters/digits/spaces/hyphens only (drop apostrophes, punctuation)
    cleaned = re.sub(r"[^a-zA-Z0-9\s\-]", " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    words = cleaned.split()
    if not words:
        return None
    cleaned = " ".join(words[:10])
    if len(cleaned) > 80:
        cleaned = cleaned[:80].rsplit(" ", 1)[0].strip()
    return cleaned or None


def _news_items_from_response(data: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for task in data.get("tasks") or []:
        for result in task.get("result") or []:
            for item in result.get("items") or []:
                if not isinstance(item, dict):
                    continue
                title = item.get("title") or item.get("url")
                if not title:
                    continue
                out.append(
                    {
                        "title": str(title),
                        "url": item.get("url"),
                        "domain": item.get("domain") or item.get("source"),
                        "source": item.get("source") or item.get("domain"),
                        "timestamp": item.get("timestamp"),
                        "snippet": item.get("description") or item.get("snippet"),
                        "rank_absolute": item.get("rank_absolute"),
                        "raw_type": item.get("type"),
                    }
                )
    return out


def _organic_items_from_response(data: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for task in data.get("tasks") or []:
        for result in task.get("result") or []:
            for item in result.get("items") or []:
                if not isinstance(item, dict):
                    continue
                itype = item.get("type") or "organic"
                if itype not in {"organic", "featured_snippet"}:
                    continue
                title = item.get("title") or item.get("url")
                url = item.get("url")
                if not title or not url:
                    continue
                out.append(
                    {
                        "title": str(title),
                        "url": url,
                        "domain": item.get("domain"),
                        "source": item.get("domain"),
                        "timestamp": item.get("timestamp"),
                        "snippet": item.get("description") or item.get("snippet"),
                        "rank_absolute": item.get("rank_absolute"),
                        "raw_type": itype,
                    }
                )
    return out


def _trends_from_response(data: dict[str, Any], *, keywords: list[str]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    related_queries: list[str] = []
    related_topics: list[str] = []
    graph_points: list[dict[str, Any]] = []
    for task in data.get("tasks") or []:
        for result in task.get("result") or []:
            for item in result.get("items") or []:
                if not isinstance(item, dict):
                    continue
                itype = item.get("type")
                items.append({"type": itype, "data": item.get("data")})
                if itype == "google_trends_graph":
                    for point in item.get("data") or []:
                        if isinstance(point, dict):
                            graph_points.append(point)
                if itype == "google_trends_queries_list":
                    for bucket in ("rising", "top"):
                        for row in (item.get("data") or {}).get(bucket) or []:
                            q = row.get("query") if isinstance(row, dict) else None
                            if q:
                                related_queries.append(str(q))
                if itype == "google_trends_topics_list":
                    for bucket in ("rising", "top"):
                        for row in (item.get("data") or {}).get(bucket) or []:
                            t = None
                            if isinstance(row, dict):
                                t = row.get("topic_title") or row.get("title")
                            if t:
                                related_topics.append(str(t))
    rising = _trend_is_rising(graph_points)
    return {
        "keywords": keywords,
        "items": items,
        "graph_points": graph_points[:50],
        "related_queries": related_queries[:20],
        "related_topics": related_topics[:20],
        "rising": rising,
    }


def _trend_is_rising(graph_points: list[dict[str, Any]]) -> bool | None:
    values: list[float] = []
    for p in graph_points:
        vals = p.get("values")
        if isinstance(vals, list) and vals:
            try:
                values.append(float(vals[0]))
            except (TypeError, ValueError):
                continue
        elif p.get("value") is not None:
            try:
                values.append(float(p["value"]))
            except (TypeError, ValueError):
                continue
    if len(values) < 4:
        return None
    first = sum(values[: max(1, len(values) // 3)]) / max(1, len(values) // 3)
    last = sum(values[-max(1, len(values) // 3) :]) / max(1, len(values) // 3)
    if first <= 0:
        return last > 0
    return last >= first * 1.15


def _search_volume_from_response(data: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for task in data.get("tasks") or []:
        for result in task.get("result") or []:
            if not isinstance(result, dict):
                continue
            keyword = result.get("keyword")
            if not keyword:
                continue
            out.append(
                {
                    "keyword": str(keyword),
                    "search_volume": result.get("search_volume"),
                    "competition": result.get("competition"),
                    "cpc": result.get("cpc"),
                    "monthly_searches": result.get("monthly_searches"),
                }
            )
    return out
