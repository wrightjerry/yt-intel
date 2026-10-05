"""Phase 7B fit / packaging / novelty heuristics (deterministic, no LLM)."""

from __future__ import annotations

from typing import Any

from app.market.demand_themes import _tokenize, title_jaccard
from app.opportunity.scoring import clamp100, performance_score_from_metrics


def novelty_vs_titles(candidate_title: str | None, recent_titles: list[str]) -> float | None:
    """High when candidate title shares little token overlap with recent videos."""
    if not candidate_title or not recent_titles:
        return None
    max_j = 0.0
    for t in recent_titles:
        max_j = max(max_j, title_jaccard(candidate_title, t))
    return clamp100((1.0 - max_j) * 100.0)


def framework_fit_from_pattern(
    *,
    median_rel: float | None,
    breakout_rate: float | None,
    channel_count: int,
    generality: str | None,
) -> float | None:
    base = performance_score_from_metrics(
        median_rel=median_rel,
        breakout_rate=breakout_rate,
        channel_count=channel_count,
    )
    if base is None:
        return None
    if generality == "multi_channel":
        return clamp100(base + 5.0)
    if generality == "insufficient_evidence":
        return clamp100(base - 15.0)
    return base


def framework_fit_from_theme(
    theme_title: str | None,
    framework_patterns: list[dict[str, Any]],
) -> float | None:
    """Best multi-channel framework whose label overlaps the theme title."""
    if not theme_title:
        return None
    theme_tok = _tokenize(theme_title)
    if not theme_tok:
        return None
    best: float | None = None
    for p in framework_patterns:
        label = str(p.get("label") or "")
        label_tok = _tokenize(label)
        if not label_tok:
            continue
        inter = len(theme_tok & label_tok)
        if inter < 1 and title_jaccard(theme_title, label) < 0.25:
            continue
        scored = framework_fit_from_pattern(
            median_rel=p.get("median_relative_performance"),
            breakout_rate=p.get("breakout_rate"),
            channel_count=int(p.get("channel_count") or 0),
            generality=p.get("generality"),
        )
        if scored is None:
            continue
        best = scored if best is None else max(best, scored)
    return best


def packaging_fit_from_boards(
    titles_board: dict[str, Any] | None,
    thumb_rel_board: dict[str, Any] | None,
) -> float | None:
    """Workspace packaging strength from title + title↔thumb multi-channel patterns."""
    parts: list[float] = []

    for p in (titles_board or {}).get("patterns") or []:
        if p.get("generality") != "multi_channel" and (p.get("channel_count") or 0) < 3:
            continue
        br = p.get("breakout_rate")
        if br is None:
            continue
        # breakout_rate 0–1 → 0–100, mild lift for larger n
        n = int(p.get("n") or 0)
        lift = 5.0 if n >= 30 else 0.0
        parts.append(min(100.0, float(br) * 100.0 * 1.4 + lift))

    for p in (thumb_rel_board or {}).get("patterns") or []:
        if p.get("generality") != "multi_channel" and (p.get("channel_count") or 0) < 3:
            continue
        br = p.get("breakout_rate")
        if br is None:
            continue
        parts.append(min(100.0, float(br) * 100.0 * 1.3))

    if not parts:
        return None
    parts.sort(reverse=True)
    top = parts[:5]
    return clamp100(sum(top) / len(top))


def evergreen_score(
    *,
    title: str | None = None,
    momentum: float | None = None,
    content_type: str | None = None,
    older_matched_n: int | None = None,
) -> float | None:
    """Evergreen-ness from structure only — no niche title lexicon.

    Prefer explicit content_type (discovery). Otherwise derive from momentum
    (high momentum → less evergreen). `title` is accepted for call-site
    compatibility but ignored.
    """
    _ = title  # intentionally unused (niche-agnostic)

    ct = (content_type or "").strip().lower()
    if ct == "evergreen":
        base = 80.0
    elif ct == "timely":
        base = 25.0
    elif ct == "hybrid":
        base = 55.0
    elif momentum is not None:
        # Low/steady momentum → more evergreen; hot momentum → less
        if momentum >= 70:
            base = 40.0
        elif momentum >= 50:
            base = 55.0
        else:
            base = 70.0
    else:
        return None

    if older_matched_n is not None and older_matched_n >= 5:
        base += 10.0
    return clamp100(base)


def timeliness_score(*, momentum: float | None, saturation: float | None) -> float | None:
    if momentum is None and saturation is None:
        return None
    mom = momentum if momentum is not None else 40.0
    # Rising saturation can mean timely topic still contested
    sat = saturation if saturation is not None else 40.0
    return clamp100(0.7 * mom + 0.3 * sat)


def differentiation_notes(
    *,
    gap_kinds: list[str],
    demand: float | None,
    supply: float | None,
    novelty: float | None,
    framework_fit: float | None,
    primary_source_kind: str,
) -> list[str]:
    notes: list[str] = []
    if "angle_gap" in gap_kinds or (
        demand is not None and demand >= 50 and supply is not None and supply <= 35
    ):
        notes.append(
            "Audience ask appears under-covered by recent title-overlap supply — differentiate by answering the ask, not mirroring competitor titles."
        )
    if "comment_demand_gap" in gap_kinds:
        notes.append("Comment demand is elevated relative to measured supply density.")
    if "missing_info_gap" in gap_kinds:
        notes.append("Demand family is missing-info — fill the explanation gap competitors leave open.")
    if "format_gap" in gap_kinds or primary_source_kind == "pattern":
        notes.append(
            "Format/packaging signal: consider the pattern as a vehicle for a distinct ask, not a title clone."
        )
    if novelty is not None and novelty >= 70:
        notes.append("Title-space novelty vs recent workspace uploads is relatively high.")
    if framework_fit is not None and framework_fit >= 70:
        notes.append("Related multi-channel frameworks show above-baseline relative performance.")
    if supply is not None and supply >= 70:
        notes.append("Crowded supply — differentiation must cite a specific uncovered ask or format gap.")
    # Deduplicate while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for n in notes:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def pushback_negatives(candidate_title: str | None, pushback: list[dict[str, Any]]) -> list[str]:
    if not candidate_title or not pushback:
        return []
    hits: list[str] = []
    for p in pushback[:30]:
        label = p.get("title") or ""
        if title_jaccard(candidate_title, label) >= 0.4:
            hits.append(f"Nearby pushback theme: {label}")
        if len(hits) >= 3:
            break
    return hits
