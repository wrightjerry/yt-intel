"""Seed queries for discovery runs — Market demand themes only."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.discovery.constants import MAX_SEED_QUERIES
from app.market.demand_themes import build_demand_themes

_WORD_RE = re.compile(r"[a-z0-9]+", re.I)


def _is_usable_seed(title: str) -> bool:
    """Structural filters only — do not gate on niche/business lexicon.

    Market themes already reflect this workspace's niche. Rejecting them with a
    finance token list would break Discovery for non-finance channels.
    """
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
    return True


def build_seed_queries(db: Session, workspace_id: str, *, limit: int = MAX_SEED_QUERIES) -> list[str]:
    """Build discovery seeds from Market demand themes only (no hardcoded niche defaults)."""
    seeds: list[str] = []
    cap = max(1, limit)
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
            if len(seeds) >= cap:
                break
    except Exception:
        return []

    return seeds[:cap]
