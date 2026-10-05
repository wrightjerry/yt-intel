"""Relevance scoring for discovery items — seed-query overlap only (niche-agnostic)."""

from __future__ import annotations

import re
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return set(_TOKEN_RE.findall(text.lower()))


def relevance_score(
    title: str | None,
    summary: str | None = None,
    *,
    query: str | None = None,
) -> float:
    """0–100 fit vs the Market seed that found this item.

    No hardcoded niche lexicon. Items without a seed query score 0 (reject).
    """
    q = (query or "").strip()
    if not q:
        return 0.0
    return _seed_overlap_score(title, summary, query=q)


def _seed_overlap_score(title: str | None, summary: str | None, *, query: str) -> float:
    q_toks = tokenize(query)
    doc = tokenize(title) | tokenize(summary)
    if not q_toks:
        return 50.0 if title else 0.0
    if not doc:
        return 0.0
    overlap = len(q_toks & doc)
    if overlap == 0:
        # Soft floor for search hits that don't echo seed tokens in title/snippet
        return 40.0 if title else 0.0
    base = 45.0 + min(50.0, overlap * 15.0)
    return max(0.0, min(100.0, base))


def is_relevant(
    title: str | None,
    summary: str | None = None,
    *,
    threshold: float = 45.0,
    query: str | None = None,
) -> bool:
    return relevance_score(title, summary, query=query) >= threshold


def classify_content_type(*, published_at_days: float | None, has_rising_trend: bool | None) -> str:
    """timely / evergreen / hybrid — simple heuristic for V1."""
    recent = published_at_days is not None and published_at_days <= 14
    if recent and has_rising_trend:
        return "hybrid"
    if recent:
        return "timely"
    if has_rising_trend:
        return "hybrid"
    return "evergreen"


def extract_topic(title: str | None) -> str:
    if not title:
        return "unknown"
    toks = _TOKEN_RE.findall(title.lower())[:12]
    return " ".join(toks) if toks else title[:80]


def item_relevance(item: dict[str, Any], *, threshold: float = 45.0) -> tuple[bool, float]:
    score = relevance_score(
        item.get("title"),
        item.get("summary") or item.get("snippet"),
        query=item.get("query"),
    )
    return score >= threshold, score
