"""Deterministic opportunity component scores (Phase 7A/7B)."""

from __future__ import annotations

from typing import Any

from app.opportunity.constants import (
    BAND_TO_SCORE,
    DEFAULT_WEIGHT_PROFILE,
    NEGATIVE_COMPONENT_KEYS,
    POSITIVE_COMPONENT_KEYS,
    WEIGHT_PROFILES,
)


def clamp100(x: float | None) -> float | None:
    if x is None:
        return None
    return max(0.0, min(100.0, float(x)))


def band_score(band: str | None) -> float | None:
    if not band:
        return None
    return BAND_TO_SCORE.get(band)


def demand_score_from_theme(
    *,
    comment_count_sum: int,
    channel_count: int,
    score_max: float,
    family: str,
) -> float:
    """Workspace-agnostic piecewise demand (0–100)."""
    if comment_count_sum >= 500:
        vol = 95.0
    elif comment_count_sum >= 100:
        vol = 80.0
    elif comment_count_sum >= 30:
        vol = 60.0
    elif comment_count_sum >= 10:
        vol = 40.0
    else:
        vol = 20.0
    if channel_count >= 5:
        ch = 95.0
    elif channel_count >= 3:
        ch = 75.0
    elif channel_count == 2:
        ch = 50.0
    else:
        ch = 25.0
    strength = max(0.0, min(100.0, float(score_max)))
    family_boost = 5.0 if family in {"request", "question"} else (3.0 if family == "missing" else 0.0)
    return clamp100(0.45 * vol + 0.35 * ch + 0.20 * strength + family_boost) or 0.0


def performance_score_from_metrics(
    *,
    median_rel: float | None,
    breakout_rate: float | None,
    channel_count: int,
) -> float | None:
    if median_rel is None and breakout_rate is None:
        return None
    rel_part = 50.0
    if median_rel is not None:
        if median_rel >= 2.0:
            rel_part = 95.0
        elif median_rel >= 1.5:
            rel_part = 80.0
        elif median_rel >= 1.2:
            rel_part = 65.0
        elif median_rel >= 1.0:
            rel_part = 50.0
        elif median_rel >= 0.8:
            rel_part = 35.0
        else:
            rel_part = 20.0
    br_part = 50.0
    if breakout_rate is not None:
        br_part = max(0.0, min(100.0, breakout_rate * 100.0 * 1.5))
    ch_pen = 0.0 if channel_count >= 3 else (-15.0 if channel_count == 2 else -30.0)
    return clamp100(0.55 * rel_part + 0.45 * br_part + ch_pen)


def supply_score_from_n(supply_n: int | None, *, band: str | None = None) -> float | None:
    if supply_n is not None:
        if supply_n >= 30:
            return 90.0
        if supply_n >= 15:
            return 70.0
        if supply_n >= 5:
            return 45.0
        if supply_n >= 1:
            return 25.0
        return 10.0
    return band_score(band)


def audience_gap_score(*, demand: float | None, supply: float | None) -> float | None:
    if demand is None:
        return None
    if supply is None:
        return clamp100(demand * 0.7)
    return clamp100(0.65 * demand + 0.35 * (100.0 - supply))


def combine_opportunity_score(
    components: dict[str, float | None],
    *,
    profile: str = DEFAULT_WEIGHT_PROFILE,
) -> float | None:
    weights = WEIGHT_PROFILES.get(profile) or WEIGHT_PROFILES[DEFAULT_WEIGHT_PROFILE]
    num = 0.0
    den = 0.0
    for k in POSITIVE_COMPONENT_KEYS:
        v = components.get(k)
        w = weights.get(k, 0.0)
        if v is None or w <= 0:
            continue
        num += w * float(v)
        den += w
    if den <= 0:
        return None
    base = num / den

    sub = 0.0
    sub_w = 0.0
    for k in NEGATIVE_COMPONENT_KEYS:
        v = components.get(k)
        w = weights.get(k, 0.0)
        if v is None or w <= 0:
            continue
        sub += w * float(v)
        sub_w += w
    if sub_w > 0:
        base = base - 0.35 * (sub / sub_w)
    return clamp100(base)


def confidence_score(
    *,
    channel_count: int,
    evidence_n: int,
    generality: str | None,
    null_components: int,
    total_components: int,
) -> float:
    if channel_count >= 5:
        ch = 90.0
    elif channel_count >= 3:
        ch = 70.0
    elif channel_count == 2:
        ch = 45.0
    else:
        ch = 25.0
    if evidence_n >= 20:
        ev = 90.0
    elif evidence_n >= 8:
        ev = 70.0
    elif evidence_n >= 3:
        ev = 50.0
    else:
        ev = 25.0
    gen = 80.0
    if generality == "multi_channel":
        gen = 90.0
    elif generality == "channel_specific":
        gen = 40.0
    elif generality == "insufficient_evidence":
        gen = 25.0
    completeness = 100.0
    if total_components > 0:
        completeness = 100.0 * (1.0 - null_components / total_components)
    return clamp100(0.35 * ch + 0.30 * ev + 0.20 * gen + 0.15 * completeness) or 0.0


def score_bundle(
    *,
    demand: float | None,
    performance: float | None,
    supply: float | None,
    saturation: float | None,
    momentum: float | None,
    audience_gap: float | None,
    emerging: float | None,
    novelty: float | None = None,
    framework_fit: float | None = None,
    packaging_fit: float | None = None,
    evergreen: float | None = None,
    timeliness: float | None = None,
    channel_count: int,
    evidence_n: int,
    generality: str | None,
    profile: str = DEFAULT_WEIGHT_PROFILE,
) -> dict[str, Any]:
    comps = {
        "demand": demand,
        "performance": performance,
        "supply": supply,
        "saturation": saturation,
        "momentum": momentum,
        "audience_gap": audience_gap,
        "emerging": emerging,
        "novelty": novelty,
        "framework_fit": framework_fit,
        "packaging_fit": packaging_fit,
        "evergreen": evergreen,
        "timeliness": timeliness,
    }
    nulls = sum(1 for v in comps.values() if v is None)
    opp = combine_opportunity_score(comps, profile=profile)
    conf = confidence_score(
        channel_count=channel_count,
        evidence_n=evidence_n,
        generality=generality,
        null_components=nulls,
        total_components=len(comps),
    )
    return {
        **comps,
        "opportunity_score": opp,
        "confidence_score": conf,
        "weight_profile": profile,
    }


def components_from_candidate_row(row: Any) -> dict[str, float | None]:
    """Extract score components from an ORM row or dict for profile re-ranking."""
    get = row.get if isinstance(row, dict) else lambda k, d=None: getattr(row, k, d)
    return {
        "demand": get("demand_score"),
        "performance": get("performance_score"),
        "supply": get("supply_score"),
        "saturation": get("saturation_risk"),
        "momentum": get("momentum_score"),
        "audience_gap": get("audience_gap_score"),
        "emerging": get("emerging_signal_score"),
        "novelty": get("novelty_score"),
        "framework_fit": get("framework_fit"),
        "packaging_fit": get("packaging_fit"),
        "evergreen": get("evergreen_score"),
        "timeliness": get("timeliness_score"),
    }
