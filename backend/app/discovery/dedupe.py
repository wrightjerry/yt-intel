"""Deduplicate / cluster discovery items into story candidates."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse, urlunparse

import numpy as np

from app.discovery.constants import (
    CONTENT_TIMELY,
    DEDUP_EMBEDDING_COSINE,
    DEDUP_TITLE_JACCARD,
    SOURCE_DATAFORSEO,
    SOURCE_EXTERNAL_YOUTUBE,
    SOURCE_MIXED,
)
from app.discovery.relevance import classify_content_type, extract_topic
from app.market.demand_themes import title_jaccard

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def normalize_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        p = urlparse(url.strip())
        if not p.scheme or not p.netloc:
            return url.strip().lower()
        path = p.path.rstrip("/") or ""
        # Keep query string — YouTube identity lives in ?v=VIDEO_ID; dropping it
        # collapses every watch URL to https://www.youtube.com/watch.
        query = p.query or ""
        return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", query, ""))
    except Exception:
        return url.strip().lower()


def content_hash(title: str | None, url: str | None) -> str:
    raw = f"{(title or '').strip().lower()}|{normalize_url(url) or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _cosine(a: list[float] | None, b: list[float] | None) -> float | None:
    if not a or not b:
        return None
    va = np.asarray(a, dtype=float)
    vb = np.asarray(b, dtype=float)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na == 0 or nb == 0:
        return None
    return float(np.dot(va, vb) / (na * nb))


def should_merge(
    *,
    url_a: str | None,
    url_b: str | None,
    title_a: str | None,
    title_b: str | None,
    hash_a: str | None,
    hash_b: str | None,
    emb_a: list[float] | None = None,
    emb_b: list[float] | None = None,
    title_threshold: float = DEDUP_TITLE_JACCARD,
    cosine_threshold: float = DEDUP_EMBEDDING_COSINE,
) -> bool:
    na, nb = normalize_url(url_a), normalize_url(url_b)
    if na and nb and na == nb:
        return True
    if hash_a and hash_b and hash_a == hash_b:
        return True
    cos = _cosine(emb_a, emb_b)
    if cos is not None and cos >= cosine_threshold:
        return True
    if title_jaccard(title_a, title_b) >= title_threshold:
        return True
    return False


def _source_kind_for_cluster(items: list[dict[str, Any]]) -> str:
    kinds = {i.get("source_kind") for i in items if i.get("source_kind")}
    if SOURCE_EXTERNAL_YOUTUBE in kinds and SOURCE_DATAFORSEO in kinds:
        return SOURCE_MIXED
    if SOURCE_EXTERNAL_YOUTUBE in kinds:
        return SOURCE_EXTERNAL_YOUTUBE
    return SOURCE_DATAFORSEO


def _days_ago(published_at: datetime | None, now: datetime) -> float | None:
    if published_at is None:
        return None
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    return max(0.0, (now - published_at).total_seconds() / 86400.0)


def cluster_items(
    items: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    rising_by_topic: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    """Merge near-duplicate items into candidate story dicts."""
    now = now or datetime.now(timezone.utc)
    rising_by_topic = rising_by_topic or {}
    if not items:
        return []

    clusters: list[list[dict[str, Any]]] = []
    for item in items:
        placed = False
        for cluster in clusters:
            rep = cluster[0]
            if should_merge(
                url_a=rep.get("url"),
                url_b=item.get("url"),
                title_a=rep.get("title"),
                title_b=item.get("title"),
                hash_a=rep.get("content_hash"),
                hash_b=item.get("content_hash"),
                emb_a=rep.get("embedding"),
                emb_b=item.get("embedding"),
            ):
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    candidates: list[dict[str, Any]] = []
    for cluster in clusters:
        rep = max(cluster, key=lambda x: float(x.get("relevance_score") or 0))
        title = str(rep.get("title") or "Untitled")
        topic = extract_topic(title)
        urls = sorted({normalize_url(i.get("url")) for i in cluster if i.get("url")})
        key_basis = urls[0] if urls and urls[0] else content_hash(title, None)
        canonical_key = hashlib.sha256(f"discovery|{key_basis}".encode("utf-8")).hexdigest()[:40]

        evidence = []
        for i in cluster:
            evidence.append(
                {
                    "kind": i.get("source_kind"),
                    "provider": i.get("provider"),
                    "title": i.get("title"),
                    "url": i.get("url"),
                    "publisher": i.get("publisher") or i.get("source") or i.get("domain"),
                    "published_at": i.get("published_at").isoformat()
                    if isinstance(i.get("published_at"), datetime)
                    else i.get("published_at"),
                    "external_id": i.get("external_id"),
                    "query": i.get("query"),
                }
            )

        published_dates = [
            i["published_at"]
            for i in cluster
            if isinstance(i.get("published_at"), datetime)
        ]
        published_at = min(published_dates) if published_dates else None
        days = _days_ago(published_at, now)
        rising = rising_by_topic.get(topic)
        # Also check query-level rising flags on items
        for i in cluster:
            if i.get("trend_rising") is True:
                rising = True
        content_type = classify_content_type(published_at_days=days, has_rising_trend=rising)

        why_now_parts = []
        if days is not None and days <= 7:
            why_now_parts.append("Recent coverage in the last week")
        if rising:
            why_now_parts.append("Search interest appears to be rising")
        if not why_now_parts:
            why_now_parts.append("Surfaced from external discovery")

        source_kind = _source_kind_for_cluster(cluster)
        relevance = max(float(i.get("relevance_score") or 0) for i in cluster)
        summaries = [i.get("summary") for i in cluster if i.get("summary")]
        summary = summaries[0] if summaries else None

        candidates.append(
            {
                "canonical_key": canonical_key,
                "source_kind": source_kind,
                "title": title,
                "topic": topic,
                "angle": title,
                "summary": summary,
                "why_now": "; ".join(why_now_parts),
                "economic_mechanism": None,
                "content_type": content_type if content_type in {"timely", "evergreen", "hybrid"} else CONTENT_TIMELY,
                "evidence_json": evidence,
                "published_at": published_at,
                "relevance_score": relevance,
                "novelty_score": None,  # filled later vs workspace titles
                "embedding": rep.get("embedding"),
                "metadata_json": {
                    "source_count": len(cluster),
                    "urls": [u for u in urls if u],
                    "queries": sorted({i.get("query") for i in cluster if i.get("query")}),
                },
            }
        )
    return candidates
