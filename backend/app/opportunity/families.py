"""Collapse near-duplicate opportunity candidates into families (Phase 7C)."""

from __future__ import annotations

import hashlib
from typing import Any

from app.market.demand_themes import title_jaccard

FAMILY_JACCARD = 0.55


class _UF:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, i: int) -> int:
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def assign_families(
    candidates: list[dict[str, Any]],
    *,
    jaccard_threshold: float = FAMILY_JACCARD,
) -> list[dict[str, Any]]:
    """Mutate candidates with family_id / is_family_primary / family_size."""
    n = len(candidates)
    if n == 0:
        return candidates

    uf = _UF(n)
    titles = [str(c.get("title") or "") for c in candidates]
    for i in range(n):
        for j in range(i + 1, n):
            # Don't merge demand themes with format patterns unless titles really match
            if candidates[i].get("primary_source_kind") != candidates[j].get("primary_source_kind"):
                if title_jaccard(titles[i], titles[j]) < 0.7:
                    continue
            if title_jaccard(titles[i], titles[j]) >= jaccard_threshold:
                uf.union(i, j)

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(uf.find(i), []).append(i)

    for root, idxs in groups.items():
        # Stable family id from sorted canonical keys
        keys = sorted(candidates[i]["canonical_key"] for i in idxs)
        fam_id = hashlib.sha256("|".join(keys).encode("utf-8")).hexdigest()[:40]
        # Primary = best opportunity then confidence
        primary_i = max(
            idxs,
            key=lambda i: (
                candidates[i].get("opportunity_score") is not None,
                candidates[i].get("opportunity_score") or 0.0,
                candidates[i].get("confidence_score") or 0.0,
            ),
        )
        size = len(idxs)
        for i in idxs:
            candidates[i]["family_id"] = fam_id
            candidates[i]["family_size"] = size
            candidates[i]["is_family_primary"] = i == primary_i

    return candidates
