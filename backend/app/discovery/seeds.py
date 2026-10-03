"""Seed queries for discovery runs."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.discovery.constants import DEFAULT_SEED_QUERIES, MAX_SEED_QUERIES
from app.discovery.relevance import relevance_score
from app.market.demand_themes import build_demand_themes

_WORD_RE = re.compile(r"[a-z0-9]+", re.I)


def _is_usable_seed(title: str) -> bool:
    """Reject conversational audience asks that make poor news/trend queries."""
    t = title.strip()
    if len(t) < 8 or len(t) > 80:
        return False
    words = _WORD_RE.findall(t.lower())
    if len(words) < 2 or len(words) > 10:
        return False
    low = t.lower()
    if any(
        p in low
        for p in (
            "explain it to me",
            "eli5",
            "like i'm 5",
            "like i'm 4",
            "like i am",
            "please explain",
            "can someone",
            "does anyone",
        )
    ):
        return False
    return relevance_score(t) >= 40.0


def build_seed_queries(db: Session, workspace_id: str, *, limit: int = MAX_SEED_QUERIES) -> list[str]:
    """Prefer strong business-relevant Phase 6 themes; fall back to default seeds."""
    seeds: list[str] = []
    try:
        demand = build_demand_themes(db, workspace_id)
        themes = sorted(
            demand.get("themes") or [],
            key=lambda t: (t.get("channel_count", 0), t.get("comment_count_sum", 0)),
            reverse=True,
        )
        for t in themes:
            title = (t.get("title") or "").strip()
            if not title or not _is_usable_seed(title):
                continue
            if title.lower() not in {s.lower() for s in seeds}:
                seeds.append(title)
            if len(seeds) >= max(1, limit // 2):
                break
    except Exception:
        seeds = []

    for q in DEFAULT_SEED_QUERIES:
        if len(seeds) >= limit:
            break
        if q.lower() not in {s.lower() for s in seeds}:
            seeds.append(q)
    return seeds[:limit]
