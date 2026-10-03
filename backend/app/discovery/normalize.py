"""Normalize provider payloads into common discovery item dicts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.discovery.constants import SOURCE_DATAFORSEO
from app.discovery.dedupe import content_hash
from app.discovery.relevance import item_relevance


def normalize_news_items(
    items: list[dict[str, Any]],
    *,
    query: str,
    threshold: float,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        title = item.get("title")
        summary = item.get("snippet")
        ok, score = item_relevance(
            {"title": title, "summary": summary},
            threshold=threshold,
        )
        if not ok:
            continue
        url = item.get("url")
        published_at = _parse_ts(item.get("timestamp"))
        out.append(
            {
                "provider": "dataforseo",
                "source_kind": SOURCE_DATAFORSEO,
                "external_id": url or title,
                "url": url,
                "title": title,
                "summary": summary,
                "publisher": item.get("source") or item.get("domain"),
                "domain": item.get("domain"),
                "source": item.get("source"),
                "published_at": published_at,
                "query": query,
                "relevance_score": score,
                "content_hash": content_hash(title, url),
                "raw": item,
            }
        )
    return out


def normalize_youtube_items(
    items: list[dict[str, Any]],
    *,
    threshold: float,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        ok, score = item_relevance(item, threshold=threshold)
        if not ok:
            continue
        title = item.get("title")
        url = item.get("url")
        row = dict(item)
        row["relevance_score"] = score
        row["content_hash"] = content_hash(title, url)
        out.append(row)
    return out


def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        # DataForSEO sometimes returns unix ms
        ts = float(value)
        if ts > 1e12:
            ts = ts / 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return None
    return None
