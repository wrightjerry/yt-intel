"""Cross-channel pattern boards (Phase 6B)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.content.analysis import OUTLIER_BUCKETS, UNDER_BUCKETS
from app.content.cohorts import median
from app.content.pipeline import framework_model
from app.content.title_formulas import classify_title
from app.market.constants import TAXONOMY_VERSION
from app.market.join import (
    _perf_map,
    _structure_map,
    _thumb_analysis_map,
    _workspace_channels,
)
from app.models import Video
from app.thumbnails.pipeline import thumbnail_model

BoardKey = Literal["frameworks", "titles", "thumb_archetypes", "title_thumb_rel"]
BOARD_KEYS: tuple[BoardKey, ...] = (
    "frameworks",
    "titles",
    "thumb_archetypes",
    "title_thumb_rel",
)

Generality = Literal["insufficient_evidence", "channel_specific", "multi_channel"]

MIN_N = 10
MIN_CHANNELS = 3
CONCENTRATION_SHARE = 0.5
BREAKOUT_MASS_CHANNEL_SPECIFIC = 0.7
EVIDENCE_CAP = 50


def classify_generality(
    *,
    n: int,
    channel_count: int,
    channels_positive: int,
    max_breakout_channel_share: float | None = None,
) -> Generality:
    if n < MIN_N or channel_count < MIN_CHANNELS:
        return "insufficient_evidence"
    if max_breakout_channel_share is not None and max_breakout_channel_share >= BREAKOUT_MASS_CHANNEL_SPECIFIC:
        return "channel_specific"
    if channels_positive >= 3:
        return "multi_channel"
    if channels_positive <= 1:
        return "channel_specific"
    return "channel_specific"


def concentration_flag(channel_n: dict[str, int], *, total: int | None = None) -> bool:
    if not channel_n:
        return False
    n = total if total is not None else sum(channel_n.values())
    if n <= 0:
        return False
    return max(channel_n.values()) / n >= CONCENTRATION_SHARE


def robustness_hint(*, channel_count: int, n: int, channels_positive: int) -> dict[str, int]:
    return {
        "channel_count": channel_count,
        "n": n,
        "channels_positive": channels_positive,
    }


def _label_for_row(row: dict[str, Any], board: BoardKey) -> str | None:
    if board == "frameworks":
        if not row.get("is_structured"):
            return None
        v = row.get("content_archetype")
        return str(v) if v else None
    if board == "titles":
        v = row.get("title_formula")
        return str(v) if v else None
    if board == "thumb_archetypes":
        if not row.get("is_thumb_analyzed"):
            return None
        v = row.get("thumb_archetype")
        return str(v) if v else None
    if board == "title_thumb_rel":
        if not row.get("is_thumb_analyzed"):
            return None
        v = row.get("title_thumb_relationship")
        return str(v) if v else None
    return None


def _eligible_population(rows: list[dict[str, Any]], board: BoardKey) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        if board == "frameworks" and not r.get("is_structured"):
            continue
        if board in {"thumb_archetypes", "title_thumb_rel"} and not r.get("is_thumb_analyzed"):
            continue
        if _label_for_row(r, board) is None:
            continue
        out.append(r)
    return out


def _rate(rows: list[dict[str, Any]], buckets: frozenset[str]) -> float | None:
    if not rows:
        return None
    hit = sum(1 for r in rows if r.get("performance_bucket") in buckets)
    return hit / len(rows)


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rels = [
        float(r["relative_performance"])
        for r in rows
        if r.get("relative_performance") is not None
    ]
    return {
        "n": len(rows),
        "channel_count": len({r["channel_id"] for r in rows}),
        "median_relative_performance": median(rels),
        "breakout_rate": _rate(rows, OUTLIER_BUCKETS),
        "underperformer_rate": _rate(rows, UNDER_BUCKETS),
    }


def _channels_positive(
    population: list[dict[str, Any]],
    feature_rows: list[dict[str, Any]],
) -> int:
    """Count channels where feature median rel-perf > that channel's overall median."""
    by_ch_all: dict[str, list[float]] = defaultdict(list)
    by_ch_feat: dict[str, list[float]] = defaultdict(list)
    for r in population:
        if r.get("relative_performance") is None:
            continue
        by_ch_all[r["channel_id"]].append(float(r["relative_performance"]))
    for r in feature_rows:
        if r.get("relative_performance") is None:
            continue
        by_ch_feat[r["channel_id"]].append(float(r["relative_performance"]))
    positive = 0
    for cid, feats in by_ch_feat.items():
        all_rels = by_ch_all.get(cid) or []
        if len(feats) < 2 or len(all_rels) < 3:
            continue
        fm = median(feats)
        am = median(all_rels)
        if fm is not None and am is not None and fm > am:
            positive += 1
    return positive


def _max_breakout_channel_share(feature_rows: list[dict[str, Any]]) -> float | None:
    breakouts = [r for r in feature_rows if r.get("performance_bucket") in OUTLIER_BUCKETS]
    if not breakouts:
        return None
    counts: dict[str, int] = defaultdict(int)
    for r in breakouts:
        counts[r["channel_id"]] += 1
    return max(counts.values()) / len(breakouts)


def _lean_rows(
    db: Session,
    workspace_id: str,
    board: BoardKey,
    *,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Load only the joins needed for this board (faster than full market join)."""
    s = settings or get_settings()
    channels = _workspace_channels(db, workspace_id)
    if not channels:
        return []
    by_id = {c.id: c for c in channels}
    videos = (
        db.query(Video)
        .filter(
            Video.channel_id.in_(list(by_id)),
            Video.content_format == "long_form",
        )
        .all()
    )
    if not videos:
        return []
    ids = [v.id for v in videos]
    perfs = _perf_map(db, ids, calc_version=s.calculation_version)
    videos = [v for v in videos if v.id in perfs]
    if not videos:
        return []
    ids = [v.id for v in videos]

    need_structure = board == "frameworks"
    need_thumbs = board in {"thumb_archetypes", "title_thumb_rel"}
    structures = _structure_map(db, ids, model=framework_model(s)) if need_structure else {}
    thumbs = _thumb_analysis_map(db, ids, model=thumbnail_model(s)) if need_thumbs else {}

    rows: list[dict[str, Any]] = []
    for v in videos:
        p = perfs[v.id]
        structure = structures.get(v.id)
        thumb = thumbs.get(v.id)
        rows.append(
            {
                "workspace_id": workspace_id,
                "channel_id": v.channel_id,
                "channel_title": by_id[v.channel_id].title,
                "channel_cohort": None,
                "video_id": v.id,
                "youtube_video_id": v.youtube_video_id,
                "title": v.title,
                "published_at": v.published_at,
                "duration_seconds": v.duration_seconds,
                "view_count": v.view_count,
                "views_per_day": v.views_per_day,
                "relative_performance": p.relative_performance,
                "percentile_rank": p.percentile_rank,
                "performance_bucket": p.performance_bucket,
                "age_bucket": p.age_bucket,
                "age_bucket_relative_performance": p.age_bucket_relative_performance,
                "subscriber_ratio": p.subscriber_ratio,
                "content_archetype": structure.archetype if structure else None,
                "title_formula": classify_title(v.title),
                "title_alignment": None,
                "thumb_archetype": thumb.primary_archetype if thumb else None,
                "thumb_layout": thumb.layout if thumb else None,
                "thumb_emotion": thumb.primary_emotion if thumb else None,
                "title_thumb_relationship": thumb.title_thumb_relationship if thumb else None,
                "face_present": thumb.face_present if thumb else None,
                "logo_present": thumb.logo_present if thumb else None,
                "numbers_present": thumb.numbers_present if thumb else None,
                "text_density": thumb.text_density if thumb else None,
                "overlap_score": None,
                "has_transcript_good": False,
                "is_structured": structure is not None,
                "is_thumb_analyzed": thumb is not None,
                "has_comment_collection": False,
                "taxonomy_version": TAXONOMY_VERSION,
            }
        )
    return rows


def build_pattern_board(
    db: Session,
    workspace_id: str,
    board: BoardKey,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    if board not in BOARD_KEYS:
        raise ValueError(f"invalid board: {board}")
    all_rows = _lean_rows(db, workspace_id, board, settings=settings)
    population = _eligible_population(all_rows, board)
    baseline = _summarize_rows(population)

    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in population:
        label = _label_for_row(r, board)
        if label:
            by_label[label].append(r)

    patterns: list[dict[str, Any]] = []
    for label, rows in by_label.items():
        channel_n: dict[str, int] = defaultdict(int)
        for r in rows:
            channel_n[r["channel_id"]] += 1
        summary = _summarize_rows(rows)
        ch_pos = _channels_positive(population, rows)
        max_bo = _max_breakout_channel_share(rows)
        generality = classify_generality(
            n=summary["n"],
            channel_count=summary["channel_count"],
            channels_positive=ch_pos,
            max_breakout_channel_share=max_bo,
        )
        patterns.append(
            {
                "label": label,
                **summary,
                "channels_positive": ch_pos,
                "generality": generality,
                "high_concentration": concentration_flag(channel_n, total=summary["n"]),
                "robustness": robustness_hint(
                    channel_count=summary["channel_count"],
                    n=summary["n"],
                    channels_positive=ch_pos,
                ),
                "insufficient_sample": generality == "insufficient_evidence",
            }
        )

    patterns.sort(
        key=lambda p: (
            p.get("median_relative_performance") is not None,
            p.get("median_relative_performance") or 0,
            p["n"],
        ),
        reverse=True,
    )

    return {
        "board": board,
        "baseline": {
            "label": "_baseline",
            **baseline,
            "channels_positive": None,
            "generality": None,
            "high_concentration": False,
            "robustness": None,
            "insufficient_sample": False,
        },
        "patterns": patterns,
        "taxonomy_version": TAXONOMY_VERSION,
        "population_n": len(population),
    }


def pattern_evidence(
    db: Session,
    workspace_id: str,
    board: BoardKey,
    label: str,
    *,
    limit: int = EVIDENCE_CAP,
    settings: Settings | None = None,
) -> dict[str, Any]:
    if board not in BOARD_KEYS:
        raise ValueError(f"invalid board: {board}")
    all_rows = _lean_rows(db, workspace_id, board, settings=settings)
    population = _eligible_population(all_rows, board)
    matched = [r for r in population if _label_for_row(r, board) == label]
    matched.sort(
        key=lambda r: (
            r.get("relative_performance") is not None,
            float(r["relative_performance"]) if r.get("relative_performance") is not None else -1,
        ),
        reverse=True,
    )
    cap = max(0, min(limit, EVIDENCE_CAP))
    items = matched[:cap]
    return {
        "board": board,
        "label": label,
        "total": len(matched),
        "items": items,
        "taxonomy_version": TAXONOMY_VERSION,
    }
