"""Relevance scoring for discovery items (deterministic lexicon)."""

from __future__ import annotations

import re
from typing import Any

from app.discovery.constants import IRRELEVANT_TOKENS, RELEVANT_TOKENS

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return set(_TOKEN_RE.findall(text.lower()))


def relevance_score(title: str | None, summary: str | None = None) -> float:
    """0–100 fit for business/money/economics content universe."""
    tokens = tokenize(title) | tokenize(summary)
    if not tokens:
        return 0.0
    bad = len(tokens & IRRELEVANT_TOKENS)
    good = len(tokens & RELEVANT_TOKENS)
    if bad >= 2 and good == 0:
        return 10.0
    if bad >= 1 and good == 0:
        return 20.0
    base = 25.0
    base += min(55.0, good * 12.0)
    base -= min(30.0, bad * 15.0)
    # Prefer titles that look like explanatory business stories
    title_l = (title or "").lower()
    if any(w in title_l for w in ("why", "how", "explained", "economics", "business model")):
        base += 8.0
    return max(0.0, min(100.0, base))


def is_relevant(title: str | None, summary: str | None = None, *, threshold: float = 45.0) -> bool:
    return relevance_score(title, summary) >= threshold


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
    # Keep first ~12 tokens as a rough topic label
    toks = _TOKEN_RE.findall(title.lower())[:12]
    return " ".join(toks) if toks else title[:80]


def item_relevance(item: dict[str, Any], *, threshold: float = 45.0) -> tuple[bool, float]:
    score = relevance_score(item.get("title"), item.get("summary") or item.get("snippet"))
    return score >= threshold, score
