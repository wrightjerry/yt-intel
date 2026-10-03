"""Cross-channel demand themes (Phase 6C)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from app.comments.demand import COSINE_THRESHOLD, DEMAND_FAMILIES
from app.market.constants import TAXONOMY_VERSION
from app.market.join import _workspace_channels
from app.market.patterns import classify_generality
from app.models import CommentCluster, CommentClusterMember, CommentEmbedding

TOP_CLUSTERS_PER_CHANNEL = 40
JACCARD_FALLBACK = 0.5
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return set(_TOKEN_RE.findall(text.lower()))


def title_jaccard(a: str | None, b: str | None) -> float:
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def cluster_centroid(
    embeddings: list[list[float] | np.ndarray],
) -> np.ndarray | None:
    if not embeddings:
        return None
    mats = [np.asarray(e, dtype=float) for e in embeddings]
    return np.mean(mats, axis=0)


def should_merge(
    *,
    cosine: float | None,
    jaccard: float,
    cosine_threshold: float = COSINE_THRESHOLD,
    jaccard_threshold: float = JACCARD_FALLBACK,
) -> bool:
    if cosine is not None and cosine >= cosine_threshold:
        return True
    if cosine is None and jaccard >= jaccard_threshold:
        return True
    return False


def _union_find_merge(n: int, linked: list[tuple[int, int]]) -> list[list[int]]:
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i, j in linked:
        union(i, j)
    buckets: dict[int, list[int]] = {}
    for i in range(n):
        buckets.setdefault(find(i), []).append(i)
    return list(buckets.values())


def _load_channel_clusters(
    db: Session,
    channel_ids: list[str],
    *,
    family: str,
    top_n: int = TOP_CLUSTERS_PER_CHANNEL,
) -> list[CommentCluster]:
    out: list[CommentCluster] = []
    for cid in channel_ids:
        rows = (
            db.query(CommentCluster)
            .filter(CommentCluster.channel_id == cid, CommentCluster.family == family)
            .order_by(CommentCluster.score.desc(), CommentCluster.comment_count.desc())
            .limit(top_n)
            .all()
        )
        out.extend(rows)
    return out


def _centroids_for_clusters(
    db: Session,
    clusters: list[CommentCluster],
) -> dict[str, np.ndarray | None]:
    if not clusters:
        return {}
    ids = [c.id for c in clusters]
    members = (
        db.query(CommentClusterMember)
        .filter(CommentClusterMember.cluster_id.in_(ids))
        .all()
    )
    by_cluster: dict[str, list[str]] = defaultdict(list)
    emb_ids: set[str] = set()
    for m in members:
        by_cluster[m.cluster_id].append(m.embedding_id)
        emb_ids.add(m.embedding_id)
    embeddings = {
        e.id: e.embedding
        for e in db.query(CommentEmbedding).filter(CommentEmbedding.id.in_(list(emb_ids) or ["__none__"])).all()
    }
    out: dict[str, np.ndarray | None] = {}
    for c in clusters:
        vecs = [embeddings[eid] for eid in by_cluster.get(c.id, []) if eid in embeddings]
        out[c.id] = cluster_centroid(vecs)
    return out


def _merge_family_clusters(
    clusters: list[CommentCluster],
    centroids: dict[str, np.ndarray | None],
) -> list[list[CommentCluster]]:
    n = len(clusters)
    if n == 0:
        return []
    linked: list[tuple[int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            # Never merge two clusters from the same channel into one theme edge
            # (they already competed within-channel); still allow via transitive? Spec:
            # cross-channel alignment — skip same-channel pairs.
            if clusters[i].channel_id == clusters[j].channel_id:
                continue
            ci = centroids.get(clusters[i].id)
            cj = centroids.get(clusters[j].id)
            cos = float(_cosine(ci, cj)) if ci is not None and cj is not None else None
            jac = title_jaccard(clusters[i].title, clusters[j].title)
            if should_merge(cosine=cos, jaccard=jac):
                linked.append((i, j))
    groups = _union_find_merge(n, linked)
    return [[clusters[i] for i in g] for g in groups]


def _theme_from_group(
    group: list[CommentCluster],
    *,
    family: str,
    channel_titles: dict[str, str],
) -> dict[str, Any]:
    canonical = max(group, key=lambda c: (c.score, c.comment_count))
    channel_ids = sorted({c.channel_id for c in group})
    comment_sum = sum(int(c.comment_count or 0) for c in group)
    video_sum = sum(int(c.video_count or 0) for c in group)
    like_sum = sum(int(c.like_sum or 0) for c in group)
    score_max = max(float(c.score or 0) for c in group)
    generality = classify_generality(
        n=comment_sum,
        channel_count=len(channel_ids),
        channels_positive=len(channel_ids),
    )
    theme_id = f"{family}:{canonical.id}"
    return {
        "theme_id": theme_id,
        "family": family,
        "title": canonical.title,
        "channel_count": len(channel_ids),
        "comment_count_sum": comment_sum,
        "video_count_sum": video_sum,
        "like_sum": like_sum,
        "score_max": score_max,
        "cluster_ids": [c.id for c in group],
        "channels": [
            {"channel_id": cid, "title": channel_titles.get(cid, cid)} for cid in channel_ids
        ],
        "generality": generality,
        "insufficient_sample": generality == "insufficient_evidence",
        "clusters": [
            {
                "cluster_id": c.id,
                "channel_id": c.channel_id,
                "channel_title": channel_titles.get(c.channel_id, c.channel_id),
                "title": c.title,
                "comment_count": c.comment_count,
                "video_count": c.video_count,
                "like_sum": c.like_sum,
                "score": c.score,
            }
            for c in sorted(group, key=lambda x: (-x.score, -x.comment_count))
        ],
    }


def build_demand_themes(
    db: Session,
    workspace_id: str,
    *,
    top_n: int = TOP_CLUSTERS_PER_CHANNEL,
) -> dict[str, Any]:
    channels = _workspace_channels(db, workspace_id)
    channel_ids = [c.id for c in channels]
    titles = {c.id: c.title for c in channels}
    if not channel_ids:
        return {
            "themes": [],
            "pushback": [],
            "taxonomy_version": TAXONOMY_VERSION,
            "channels_with_demand": 0,
            "theme_count": 0,
        }

    themes: list[dict[str, Any]] = []
    for family in DEMAND_FAMILIES:
        clusters = _load_channel_clusters(db, channel_ids, family=family, top_n=top_n)
        centroids = _centroids_for_clusters(db, clusters)
        groups = _merge_family_clusters(clusters, centroids)
        for g in groups:
            themes.append(_theme_from_group(g, family=family, channel_titles=titles))

    themes.sort(
        key=lambda t: (
            t["channel_count"],
            t["comment_count_sum"],
            t["score_max"],
        ),
        reverse=True,
    )

    # Pushback: top clusters listed separately (not theme-merged into demand score)
    pushback_clusters = _load_channel_clusters(
        db, channel_ids, family="pushback", top_n=min(15, top_n)
    )
    pushback = [
        {
            "cluster_id": c.id,
            "channel_id": c.channel_id,
            "channel_title": titles.get(c.channel_id, c.channel_id),
            "title": c.title,
            "comment_count": c.comment_count,
            "video_count": c.video_count,
            "like_sum": c.like_sum,
            "score": c.score,
        }
        for c in sorted(pushback_clusters, key=lambda x: (-x.score, -x.comment_count))[:40]
    ]

    ch_with = {
        row[0]
        for row in db.query(CommentCluster.channel_id)
        .filter(
            CommentCluster.channel_id.in_(channel_ids),
            CommentCluster.family.in_(list(DEMAND_FAMILIES)),
        )
        .distinct()
        .all()
    }

    return {
        "themes": themes,
        "pushback": pushback,
        "taxonomy_version": TAXONOMY_VERSION,
        "channels_with_demand": len(ch_with),
        "theme_count": len(themes),
    }


def get_demand_theme(
    db: Session,
    workspace_id: str,
    theme_id: str,
    *,
    top_n: int = TOP_CLUSTERS_PER_CHANNEL,
) -> dict[str, Any] | None:
    board = build_demand_themes(db, workspace_id, top_n=top_n)
    for t in board["themes"]:
        if t["theme_id"] == theme_id:
            return {**t, "taxonomy_version": TAXONOMY_VERSION}
    return None
