"""Market map component matrix (Phase 6C) — not opportunity scores."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.content.analysis import OUTLIER_BUCKETS
from app.content.cohorts import median
from app.market.constants import TAXONOMY_VERSION
from app.market.demand_themes import _tokenize, build_demand_themes
from app.market.join import _perf_map, _workspace_channels
from app.market.patterns import build_pattern_board
from app.models import Video

Band = Literal["High", "Med", "Low", "Unknown"]
SatBand = Literal["Rising", "Flat", "Unknown"]
RECENT_DAYS = 90
PERF_MIN_N = 5


def _tertile_band(value: float, cuts: tuple[float, float] | None) -> Band:
    if cuts is None:
        return "Unknown"
    lo, hi = cuts
    if value >= hi:
        return "High"
    if value >= lo:
        return "Med"
    return "Low"


def _tertile_cuts(values: list[float]) -> tuple[float, float] | None:
    if len(values) < 3:
        return None
    xs = sorted(values)
    n = len(xs)
    return xs[n // 3], xs[(2 * n) // 3]


def _match_videos_to_theme(
    videos: list[Video],
    theme_title: str,
    *,
    published_after: datetime | None = None,
    published_before: datetime | None = None,
) -> list[Video]:
    theme_tokens = _tokenize(theme_title)
    if not theme_tokens:
        return []
    out: list[Video] = []
    for v in videos:
        if published_after and (not v.published_at or v.published_at < published_after):
            continue
        if published_before and (not v.published_at or v.published_at > published_before):
            continue
        vt = _tokenize(v.title)
        if not vt:
            continue
        # Require at least 2 overlapping tokens or ≥40% of theme tokens
        inter = len(theme_tokens & vt)
        if inter >= 2 or (inter / len(theme_tokens) >= 0.4):
            out.append(v)
    return out


def _perf_stats(
    videos: list[Video],
    perfs: dict,
) -> tuple[float | None, float | None, int]:
    rels: list[float] = []
    breakouts = 0
    for v in videos:
        p = perfs.get(v.id)
        if not p or p.relative_performance is None:
            continue
        rels.append(float(p.relative_performance))
        if p.performance_bucket in OUTLIER_BUCKETS:
            breakouts += 1
    if not rels:
        return None, None, 0
    return median(rels), breakouts / len(rels), len(rels)


def build_map_board(db: Session, workspace_id: str) -> dict[str, Any]:
    channels = _workspace_channels(db, workspace_id)
    channel_ids = [c.id for c in channels]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=RECENT_DAYS)

    videos = (
        db.query(Video)
        .filter(Video.channel_id.in_(channel_ids or ["__none__"]), Video.content_format == "long_form")
        .all()
        if channel_ids
        else []
    )
    from app.config import get_settings

    perfs = _perf_map(db, [v.id for v in videos], calc_version=get_settings().calculation_version)

    demand = build_demand_themes(db, workspace_id)
    # Prefer multi-channel / larger themes for the map (cap for scannability)
    theme_candidates = [
        t
        for t in demand["themes"]
        if t["channel_count"] >= 2 or t["comment_count_sum"] >= 10
    ][:60]

    comment_vals = [float(t["comment_count_sum"]) for t in theme_candidates]
    demand_cuts = _tertile_cuts(comment_vals)

    rows: list[dict[str, Any]] = []
    for t in theme_candidates:
        matched_all = _match_videos_to_theme(videos, t["title"])
        matched_recent = _match_videos_to_theme(videos, t["title"], published_after=cutoff)
        matched_older = _match_videos_to_theme(videos, t["title"], published_before=cutoff)

        supply_n = len(matched_recent)
        med_all, br_all, n_all = _perf_stats(matched_all, perfs)
        med_recent, br_recent, n_recent = _perf_stats(matched_recent, perfs)
        med_older, br_older, n_older = _perf_stats(matched_older, perfs)

        if n_all >= PERF_MIN_N and med_all is not None:
            # Performance band vs workspace median of matched? Use absolute-ish tertiles later; simple:
            perf_band: Band = "High" if med_all >= 1.2 else ("Med" if med_all >= 0.8 else "Low")
            perf_value = med_all
        else:
            perf_band = "Unknown"
            perf_value = None

        if n_recent >= PERF_MIN_N and n_older >= PERF_MIN_N and med_recent is not None and med_older is not None:
            if med_recent > med_older * 1.05:
                momentum: Band = "High"
            elif med_recent < med_older * 0.95:
                momentum = "Low"
            else:
                momentum = "Med"
        else:
            momentum = "Unknown"

        # Saturation: rising recent supply vs older half, flat/falling breakout
        older_supply = len(matched_older)
        if supply_n >= 3 and older_supply >= 0:
            rising_supply = supply_n > max(older_supply * 0.5, 2)  # rough: more recent than half older period mass
            br_flat = True
            if br_recent is not None and br_older is not None:
                br_flat = br_recent <= br_older * 1.05
            elif br_all is not None:
                br_flat = br_all < 0.25
            saturation: SatBand = "Rising" if rising_supply and br_flat else "Flat"
        else:
            saturation = "Unknown"

        rows.append(
            {
                "row_id": f"demand:{t['theme_id']}",
                "kind": "demand_theme",
                "label": t["title"],
                "family": t["family"],
                "channel_count": t["channel_count"],
                "n": t["comment_count_sum"],
                "demand": _tertile_band(float(t["comment_count_sum"]), demand_cuts),
                "supply": (
                    "High" if supply_n >= 15 else ("Med" if supply_n >= 5 else ("Low" if supply_n >= 1 else "Unknown"))
                ),
                "supply_n_90d": supply_n,
                "performance": perf_band,
                "performance_median": perf_value,
                "performance_n": n_all,
                "momentum": momentum,
                "saturation": saturation,
                "generality": t["generality"],
                "ref_id": t["theme_id"],
            }
        )

    # Framework pattern rows (packaging map)
    fw = build_pattern_board(db, workspace_id, "frameworks")
    for p in fw["patterns"][:25]:
        rows.append(
            {
                "row_id": f"pattern:frameworks:{p['label']}",
                "kind": "framework_pattern",
                "label": p["label"],
                "family": "framework",
                "channel_count": p["channel_count"],
                "n": p["n"],
                "demand": "Unknown",
                "supply": (
                    "High"
                    if p["n"] >= 80
                    else ("Med" if p["n"] >= 30 else "Low")
                ),
                "supply_n_90d": None,
                "performance": (
                    "High"
                    if (p.get("median_relative_performance") or 0) >= 1.2
                    else (
                        "Med"
                        if (p.get("median_relative_performance") or 0) >= 0.8
                        else "Low"
                    )
                    if p.get("median_relative_performance") is not None and p["n"] >= PERF_MIN_N
                    else "Unknown"
                ),
                "performance_median": p.get("median_relative_performance"),
                "performance_n": p["n"],
                "momentum": "Unknown",
                "saturation": "Unknown",
                "generality": p.get("generality"),
                "ref_id": p["label"],
            }
        )

    return {
        "rows": rows,
        "taxonomy_version": TAXONOMY_VERSION,
        "note": "Market map components — not recommendations.",
    }
