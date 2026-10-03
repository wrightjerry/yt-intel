"""Generate opportunity candidates from Phase 6 Market signals (Phase 7A/7B)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.market.constants import TAXONOMY_VERSION
from app.market.demand_themes import build_demand_themes
from app.market.join import _workspace_channels, iter_market_videos
from app.market.map_board import build_map_board
from app.market.patterns import build_pattern_board
from app.models import DiscoveryCandidate, Video
from app.opportunity.constants import (
    DEFAULT_WEIGHT_PROFILE,
    MAX_PATTERN_CANDIDATES,
    MAX_THEME_CANDIDATES,
    SCORING_VERSION,
)
from app.opportunity.fit import (
    differentiation_notes,
    evergreen_score,
    framework_fit_from_pattern,
    framework_fit_from_theme,
    novelty_vs_titles,
    packaging_fit_from_boards,
    pushback_negatives,
    timeliness_score,
)
from app.opportunity.scoring import (
    audience_gap_score,
    band_score,
    demand_score_from_theme,
    performance_score_from_metrics,
    score_bundle,
    supply_score_from_n,
)


def _canonical_key(kind: str, ref: str) -> str:
    raw = f"{kind}|{ref}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:40]


def _map_by_theme(map_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in map_rows:
        if r.get("kind") == "demand_theme" and r.get("ref_id"):
            out[str(r["ref_id"])] = r
    return out


def _map_by_pattern(map_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in map_rows:
        if r.get("kind") == "framework_pattern" and r.get("ref_id"):
            out[str(r["ref_id"])] = r
    return out


def _emerging_outlier_count(db: Session, workspace_id: str) -> int:
    items, _ = iter_market_videos(
        db,
        workspace_id,
        min_relative_performance=2.0,
        prefer_emerging=True,
        limit=200,
    )
    return len(items)


def _recent_titles(db: Session, workspace_id: str, *, days: int = 90, limit: int = 400) -> list[str]:
    channels = _workspace_channels(db, workspace_id)
    if not channels:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        db.query(Video.title)
        .filter(
            Video.channel_id.in_([c.id for c in channels]),
            Video.published_at.isnot(None),
            Video.published_at >= cutoff,
        )
        .order_by(Video.published_at.desc())
        .limit(limit)
        .all()
    )
    return [r[0] for r in rows if r[0]]


def _scored_fields(scored: dict[str, Any]) -> dict[str, Any]:
    return {
        "demand_score": scored.get("demand"),
        "performance_score": scored.get("performance"),
        "supply_score": scored.get("supply"),
        "saturation_risk": scored.get("saturation"),
        "momentum_score": scored.get("momentum"),
        "audience_gap_score": scored.get("audience_gap"),
        "emerging_signal_score": scored.get("emerging"),
        "novelty_score": scored.get("novelty"),
        "framework_fit": scored.get("framework_fit"),
        "packaging_fit": scored.get("packaging_fit"),
        "evergreen_score": scored.get("evergreen"),
        "timeliness_score": scored.get("timeliness"),
        "opportunity_score": scored.get("opportunity_score"),
        "confidence_score": scored.get("confidence_score"),
    }


def build_candidates(
    db: Session,
    workspace_id: str,
    *,
    weight_profile: str = DEFAULT_WEIGHT_PROFILE,
) -> list[dict[str, Any]]:
    demand = build_demand_themes(db, workspace_id)
    map_board = build_map_board(db, workspace_id)
    map_rows = map_board.get("rows") or []
    theme_map = _map_by_theme(map_rows)
    pattern_map = _map_by_pattern(map_rows)
    fw = build_pattern_board(db, workspace_id, "frameworks")
    titles_board = build_pattern_board(db, workspace_id, "titles")
    thumb_rel_board = build_pattern_board(db, workspace_id, "title_thumb_rel")
    packaging_workspace = packaging_fit_from_boards(titles_board, thumb_rel_board)
    recent_titles = _recent_titles(db, workspace_id)
    pushback = demand.get("pushback") or []
    fw_patterns = fw.get("patterns") or []
    emerging_n = _emerging_outlier_count(db, workspace_id)
    emerging_base = min(100.0, 20.0 + emerging_n * 3.0) if emerging_n else 0.0

    now = datetime.now(timezone.utc)
    candidates: list[dict[str, Any]] = []

    themes = sorted(
        demand.get("themes") or [],
        key=lambda t: (t.get("channel_count", 0), t.get("comment_count_sum", 0)),
        reverse=True,
    )[:MAX_THEME_CANDIDATES]

    for t in themes:
        theme_id = t["theme_id"]
        title = t.get("title") or theme_id
        mrow = theme_map.get(theme_id) or {}
        gap_kinds: list[str] = []
        if t.get("family") in {"request", "question"}:
            gap_kinds.append("audience_gap")
        if t.get("family") == "missing":
            gap_kinds.append("missing_info_gap")
        supply_n = mrow.get("supply_n_90d")
        supply = supply_score_from_n(
            int(supply_n) if supply_n is not None else None,
            band=mrow.get("supply"),
        )
        demand_s = demand_score_from_theme(
            comment_count_sum=int(t.get("comment_count_sum") or 0),
            channel_count=int(t.get("channel_count") or 0),
            score_max=float(t.get("score_max") or 0),
            family=str(t.get("family") or ""),
        )
        if demand_s >= 55 and (supply is None or supply <= 55):
            gap_kinds.append("comment_demand_gap")
        if supply is not None and supply <= 35 and demand_s >= 50:
            gap_kinds.append("angle_gap")

        perf = performance_score_from_metrics(
            median_rel=mrow.get("performance_median"),
            breakout_rate=None,
            channel_count=int(t.get("channel_count") or 0),
        )
        if perf is None:
            perf = band_score(mrow.get("performance"))

        sat = band_score(mrow.get("saturation"))
        mom = band_score(mrow.get("momentum"))
        aud = audience_gap_score(demand=demand_s, supply=supply)
        emerging_s = emerging_base if emerging_n else None

        novelty = novelty_vs_titles(title, recent_titles)
        fw_fit = framework_fit_from_theme(title, fw_patterns)
        pack = packaging_workspace
        evergreen = evergreen_score(title=title, momentum=mom)
        timely = timeliness_score(momentum=mom, saturation=sat)

        evidence_n = int(t.get("comment_count_sum") or 0)
        channel_count = int(t.get("channel_count") or 0)
        generality = t.get("generality")
        scored = score_bundle(
            demand=demand_s,
            performance=perf,
            supply=supply,
            saturation=sat,
            momentum=mom,
            audience_gap=aud,
            emerging=emerging_s,
            novelty=novelty,
            framework_fit=fw_fit,
            packaging_fit=pack,
            evergreen=evergreen,
            timeliness=timely,
            channel_count=channel_count,
            evidence_n=min(evidence_n, 100),
            generality=generality,
            profile=weight_profile,
        )

        gap_list = sorted(set(gap_kinds)) or ["audience_gap"]
        negatives: list[str] = []
        if supply is not None and supply >= 70:
            negatives.append("High content supply in the last 90 days (title-overlap heuristic).")
        if sat is not None and sat >= 70:
            negatives.append("Saturation risk elevated (rising supply / soft breakout signal).")
        if generality == "insufficient_evidence":
            negatives.append("Thin sample — treat as exploratory.")
        if generality == "channel_specific":
            negatives.append("Signal may be channel-specific rather than market-wide.")
        if channel_count < 3:
            negatives.append("Fewer than 3 independent channels contribute.")
        negatives.extend(pushback_negatives(title, pushback))

        notes = differentiation_notes(
            gap_kinds=gap_list,
            demand=demand_s,
            supply=supply,
            novelty=novelty,
            framework_fit=fw_fit,
            primary_source_kind="demand_theme",
        )

        evidence = [
            {
                "kind": "demand_theme",
                "ref_id": theme_id,
                "label": title,
                "meta": {
                    "family": t.get("family"),
                    "channel_count": channel_count,
                    "comment_count_sum": t.get("comment_count_sum"),
                },
            }
        ]
        for c in (t.get("clusters") or [])[:8]:
            evidence.append(
                {
                    "kind": "cluster",
                    "ref_id": c.get("cluster_id"),
                    "label": c.get("title"),
                    "meta": {
                        "channel_id": c.get("channel_id"),
                        "channel_title": c.get("channel_title"),
                        "comment_count": c.get("comment_count"),
                    },
                }
            )

        candidates.append(
            {
                "canonical_key": _canonical_key("demand_theme", theme_id),
                "title": title,
                "primary_source_kind": "demand_theme",
                "primary_source_ref": theme_id,
                "gap_kinds": gap_list,
                "angle_text": title,
                "generality": generality,
                "channel_count": channel_count,
                "evidence_n": evidence_n,
                "negatives": negatives,
                "differentiation_notes": notes,
                "components_json": {
                    "why": {
                        "family": t.get("family"),
                        "comment_count_sum": t.get("comment_count_sum"),
                        "channel_count": channel_count,
                        "map_supply_n_90d": supply_n,
                        "map_performance_median": mrow.get("performance_median"),
                    },
                    "scores": scored,
                },
                "evidence": evidence,
                "taxonomy_version": TAXONOMY_VERSION,
                "scoring_version": SCORING_VERSION,
                "calculated_at": now,
                "weight_profile": weight_profile,
                **_scored_fields(scored),
            }
        )

    patterns = [
        p
        for p in fw_patterns
        if p.get("generality") == "multi_channel" or (p.get("channel_count") or 0) >= 3
    ]
    patterns = sorted(
        patterns,
        key=lambda p: (
            p.get("median_relative_performance") is not None,
            p.get("median_relative_performance") or 0,
            p.get("n") or 0,
        ),
        reverse=True,
    )[:MAX_PATTERN_CANDIDATES]

    for p in patterns:
        label = str(p["label"])
        title = f"Format: {label}"
        mrow = pattern_map.get(label) or {}
        demand_s = None
        supply = supply_score_from_n(None, band=mrow.get("supply")) or (
            90.0 if (p.get("n") or 0) >= 80 else (60.0 if (p.get("n") or 0) >= 30 else 35.0)
        )
        perf = performance_score_from_metrics(
            median_rel=p.get("median_relative_performance"),
            breakout_rate=p.get("breakout_rate"),
            channel_count=int(p.get("channel_count") or 0),
        )
        sat = band_score(mrow.get("saturation"))
        mom = band_score(mrow.get("momentum"))
        aud = audience_gap_score(demand=55.0, supply=supply)
        novelty = novelty_vs_titles(label, recent_titles)
        fw_fit = framework_fit_from_pattern(
            median_rel=p.get("median_relative_performance"),
            breakout_rate=p.get("breakout_rate"),
            channel_count=int(p.get("channel_count") or 0),
            generality=p.get("generality"),
        )
        pack = packaging_workspace
        evergreen = evergreen_score(title=label, momentum=mom)
        timely = timeliness_score(momentum=mom, saturation=sat)

        scored = score_bundle(
            demand=demand_s,
            performance=perf,
            supply=supply,
            saturation=sat,
            momentum=mom,
            audience_gap=aud,
            emerging=emerging_base if emerging_n else None,
            novelty=novelty,
            framework_fit=fw_fit,
            packaging_fit=pack,
            evergreen=evergreen,
            timeliness=timely,
            channel_count=int(p.get("channel_count") or 0),
            evidence_n=int(p.get("n") or 0),
            generality=p.get("generality"),
            profile=weight_profile,
        )
        negatives: list[str] = []
        if (p.get("n") or 0) >= 80:
            negatives.append("This framework is already widely used in the workspace.")
        if p.get("high_concentration"):
            negatives.append("High channel concentration on this pattern.")
        if p.get("insufficient_sample"):
            negatives.append("Thin sample on this pattern.")
        negatives.extend(pushback_negatives(label, pushback))

        notes = differentiation_notes(
            gap_kinds=["format_gap"],
            demand=demand_s,
            supply=supply,
            novelty=novelty,
            framework_fit=fw_fit,
            primary_source_kind="pattern",
        )

        candidates.append(
            {
                "canonical_key": _canonical_key("pattern", f"frameworks:{label}"),
                "title": title,
                "primary_source_kind": "pattern",
                "primary_source_ref": f"frameworks:{label}",
                "gap_kinds": ["format_gap"],
                "angle_text": None,
                "generality": p.get("generality"),
                "channel_count": int(p.get("channel_count") or 0),
                "evidence_n": int(p.get("n") or 0),
                "negatives": negatives,
                "differentiation_notes": notes,
                "components_json": {
                    "why": {
                        "board": "frameworks",
                        "label": label,
                        "n": p.get("n"),
                        "median_relative_performance": p.get("median_relative_performance"),
                        "breakout_rate": p.get("breakout_rate"),
                    },
                    "scores": scored,
                },
                "evidence": [
                    {
                        "kind": "pattern",
                        "ref_id": f"frameworks:{label}",
                        "label": label,
                        "meta": {
                            "n": p.get("n"),
                            "channel_count": p.get("channel_count"),
                            "generality": p.get("generality"),
                        },
                    }
                ],
                "taxonomy_version": TAXONOMY_VERSION,
                "scoring_version": SCORING_VERSION,
                "calculated_at": now,
                "weight_profile": weight_profile,
                **_scored_fields(scored),
            }
        )

    # Discovery candidates (external YouTube + DataForSEO) — additive source
    discovery_rows = (
        db.query(DiscoveryCandidate)
        .filter(
            DiscoveryCandidate.workspace_id == workspace_id,
            DiscoveryCandidate.status == "active",
        )
        .order_by(DiscoveryCandidate.relevance_score.desc().nullslast())
        .limit(40)
        .all()
    )
    for dc in discovery_rows:
        candidates.append(
            _candidate_from_discovery(dc, recent_titles=recent_titles, weight_profile=weight_profile, now=now)
        )

    candidates.sort(
        key=lambda c: (
            c.get("opportunity_score") is not None,
            c.get("opportunity_score") or 0,
            c.get("confidence_score") or 0,
        ),
        reverse=True,
    )
    from app.opportunity.families import assign_families

    return assign_families(candidates)


def _candidate_from_discovery(
    dc: DiscoveryCandidate,
    *,
    recent_titles: list[str],
    weight_profile: str,
    now: datetime,
) -> dict[str, Any]:
    """Map a DiscoveryCandidate into the Phase 7 candidate dict.

    Missing YouTube performance / demand evidence stays None (UNKNOWN), never 0.
    """
    title = dc.title
    novelty = dc.novelty_score
    if novelty is None:
        novelty = novelty_vs_titles(title, recent_titles)

    content_type = dc.content_type or "timely"
    if content_type == "timely":
        timely = 80.0
        evergreen = 25.0
    elif content_type == "evergreen":
        timely = 25.0
        evergreen = 80.0
    else:
        timely = 65.0
        evergreen = 55.0

    rising = None
    if isinstance(dc.trend_json, dict) and dc.trend_json.get("rising") is True:
        rising = 70.0

    # Soft demand proxy only when trend/search evidence exists; else UNKNOWN
    demand_s = None
    if rising is not None:
        demand_s = 55.0
    elif dc.relevance_score is not None and dc.relevance_score >= 70:
        demand_s = 45.0

    supply = None
    if novelty is not None:
        # High novelty → lower apparent supply of similar titles
        supply = max(10.0, min(90.0, 100.0 - float(novelty)))

    evidence_list = list(dc.evidence_json or [])
    scored = score_bundle(
        demand=demand_s,
        performance=None,  # no tracked-channel relative performance for external discovery
        supply=supply,
        saturation=None,
        momentum=rising,
        audience_gap=audience_gap_score(demand=demand_s, supply=supply),
        emerging=rising,
        novelty=novelty,
        framework_fit=None,
        packaging_fit=None,
        evergreen=evergreen,
        timeliness=timely,
        channel_count=0,
        evidence_n=len(evidence_list),
        generality="insufficient_evidence",
        profile=weight_profile,
    )

    gap_kinds = ["discovery_gap"]
    if content_type == "timely":
        gap_kinds.append("timeliness_gap")
    notes = [
        f"External discovery ({dc.source_kind}).",
        "Not derived from tracked competitor demand themes.",
    ]
    if dc.why_now:
        notes.append(dc.why_now)

    evidence = [
        {
            "kind": "discovery",
            "ref_id": dc.id,
            "label": dc.title,
            "meta": {
                "source_kind": dc.source_kind,
                "content_type": content_type,
                "relevance_score": dc.relevance_score,
                "why_now": dc.why_now,
            },
        }
    ]
    for ev in evidence_list[:8]:
        evidence.append(
            {
                "kind": str(ev.get("kind") or "external"),
                "ref_id": ev.get("external_id") or ev.get("url"),
                "label": ev.get("title"),
                "meta": {
                    "url": ev.get("url"),
                    "publisher": ev.get("publisher"),
                    "provider": ev.get("provider"),
                },
            }
        )

    return {
        "canonical_key": _canonical_key("discovery", dc.canonical_key),
        "title": title,
        "primary_source_kind": dc.source_kind,
        "primary_source_ref": dc.id,
        "gap_kinds": gap_kinds,
        "angle_text": dc.angle or title,
        "generality": "insufficient_evidence",
        "channel_count": 0,
        "evidence_n": len(evidence_list),
        "negatives": [
            "No tracked-channel performance evidence yet (performance is unknown, not zero).",
        ],
        "differentiation_notes": notes,
        "components_json": {
            "why": {
                "discovery_id": dc.id,
                "source_kind": dc.source_kind,
                "content_type": content_type,
                "topic": dc.topic,
                "why_now": dc.why_now,
                "economic_mechanism": dc.economic_mechanism,
            },
            "scores": scored,
            "trend": dc.trend_json,
        },
        "evidence": evidence,
        "taxonomy_version": TAXONOMY_VERSION,
        "scoring_version": SCORING_VERSION,
        "calculated_at": now,
        "weight_profile": weight_profile,
        **_scored_fields(scored),
    }
