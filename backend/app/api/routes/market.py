"""Phase 6A Market API — workspace Overview + Outlier Radar."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.context import WorkspaceContext
from app.auth.deps import get_workspace_context
from app.auth.ownership import require_channel
from app.db.session import get_db
from app.market.cohorts import list_channel_cohorts, upsert_cohort
from app.market.constants import COHORT_VALUES, TAXONOMY_VERSION
from app.market.demand_themes import build_demand_themes, get_demand_theme
from app.market.join import build_overview, iter_market_videos
from app.market.map_board import build_map_board
from app.market.patterns import BOARD_KEYS, BoardKey, build_pattern_board, pattern_evidence
from app.schemas import (
    MarketChannelCohortsOut,
    MarketCohortPutBody,
    MarketDemandBoardOut,
    MarketDemandThemeOut,
    MarketMapOut,
    MarketMapRowOut,
    MarketOverviewOut,
    MarketPatternBoardOut,
    MarketPatternEvidenceOut,
    MarketPatternRow,
    MarketVideoRow,
    MarketVideosOut,
)

router = APIRouter(tags=["market"])


def _parse_bool(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    low = raw.strip().lower()
    if low in {"1", "true", "yes"}:
        return True
    if low in {"0", "false", "no"}:
        return False
    raise HTTPException(400, f"invalid boolean: {raw}")


def _channel_id_list(raw: str | None) -> list[str] | None:
    if not raw or not raw.strip():
        return None
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    return parts or None


@router.get("/market/overview", response_model=MarketOverviewOut)
def market_overview(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    return MarketOverviewOut(**build_overview(db, ctx.workspace_id))


@router.get("/market/videos", response_model=MarketVideosOut)
def market_videos(
    min_relative_performance: float | None = Query(default=None),
    cohort: str | None = Query(default=None),
    channel_ids: str | None = Query(default=None, description="Comma-separated channel ids"),
    published_after: datetime | None = Query(default=None),
    published_before: datetime | None = Query(default=None),
    has_structure: str | None = Query(default=None),
    has_thumb_analysis: str | None = Query(default=None),
    prefer_emerging: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort: str = Query(default="rel_perf"),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if cohort and cohort not in COHORT_VALUES and cohort != "unassigned":
        raise HTTPException(400, f"invalid cohort filter: {cohort}")
    if sort not in {"rel_perf", "published"}:
        raise HTTPException(400, "sort must be rel_perf or published")
    items, total = iter_market_videos(
        db,
        ctx.workspace_id,
        min_relative_performance=min_relative_performance,
        cohort=cohort,
        channel_ids=_channel_id_list(channel_ids),
        published_after=published_after,
        published_before=published_before,
        has_structure=_parse_bool(has_structure),
        has_thumb_analysis=_parse_bool(has_thumb_analysis),
        prefer_emerging=prefer_emerging,
        limit=limit,
        offset=offset,
        sort=sort,
    )
    return MarketVideosOut(
        items=[MarketVideoRow(**r) for r in items],
        total=total,
        taxonomy_version=TAXONOMY_VERSION,
    )


@router.get("/market/outliers", response_model=MarketVideosOut)
def market_outliers(
    min_relative_performance: float = Query(default=2.0),
    cohort: str | None = Query(default=None),
    channel_ids: str | None = Query(default=None),
    published_after: datetime | None = Query(default=None),
    published_before: datetime | None = Query(default=None),
    has_structure: str | None = Query(default=None),
    has_thumb_analysis: str | None = Query(default=None),
    prefer_emerging: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort: str = Query(default="rel_perf"),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    if cohort and cohort not in COHORT_VALUES and cohort != "unassigned":
        raise HTTPException(400, f"invalid cohort filter: {cohort}")
    if sort not in {"rel_perf", "published"}:
        raise HTTPException(400, "sort must be rel_perf or published")
    items, total = iter_market_videos(
        db,
        ctx.workspace_id,
        min_relative_performance=min_relative_performance,
        cohort=cohort,
        channel_ids=_channel_id_list(channel_ids),
        published_after=published_after,
        published_before=published_before,
        has_structure=_parse_bool(has_structure),
        has_thumb_analysis=_parse_bool(has_thumb_analysis),
        prefer_emerging=prefer_emerging,
        limit=limit,
        offset=offset,
        sort=sort,
    )
    return MarketVideosOut(
        items=[MarketVideoRow(**r) for r in items],
        total=total,
        taxonomy_version=TAXONOMY_VERSION,
    )


@router.get("/market/channel-cohorts", response_model=MarketChannelCohortsOut)
def get_market_channel_cohorts(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    return MarketChannelCohortsOut(
        items=list_channel_cohorts(db, ctx.workspace_id),
        taxonomy_version=TAXONOMY_VERSION,
    )


@router.put("/market/channel-cohorts")
def put_market_channel_cohorts(
    body: MarketCohortPutBody,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    for a in body.assignments:
        require_channel(db, ctx.workspace_id, a.channel_id)
        if a.cohort is not None and a.cohort not in COHORT_VALUES:
            raise HTTPException(400, f"invalid cohort: {a.cohort}")
        try:
            upsert_cohort(db, ctx.workspace_id, a.channel_id, a.cohort)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    db.commit()
    return MarketChannelCohortsOut(
        items=list_channel_cohorts(db, ctx.workspace_id),
        taxonomy_version=TAXONOMY_VERSION,
    )


def _board_key(raw: str) -> BoardKey:
    if raw not in BOARD_KEYS:
        raise HTTPException(400, f"board must be one of: {', '.join(BOARD_KEYS)}")
    return raw  # type: ignore[return-value]


@router.get("/market/patterns", response_model=MarketPatternBoardOut)
def market_patterns(
    board: str = Query(..., description="frameworks | titles | thumb_archetypes | title_thumb_rel"),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    key = _board_key(board)
    payload = build_pattern_board(db, ctx.workspace_id, key)
    return MarketPatternBoardOut(
        board=payload["board"],
        baseline=MarketPatternRow(**payload["baseline"]),
        patterns=[MarketPatternRow(**p) for p in payload["patterns"]],
        taxonomy_version=payload["taxonomy_version"],
        population_n=payload["population_n"],
    )


@router.get("/market/patterns/evidence", response_model=MarketPatternEvidenceOut)
def market_pattern_evidence(
    board: str = Query(...),
    label: str = Query(..., min_length=1),
    limit: int = Query(default=50, ge=1, le=50),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    key = _board_key(board)
    payload = pattern_evidence(db, ctx.workspace_id, key, label, limit=limit)
    return MarketPatternEvidenceOut(
        board=payload["board"],
        label=payload["label"],
        total=payload["total"],
        items=[MarketVideoRow(**r) for r in payload["items"]],
        taxonomy_version=payload["taxonomy_version"],
    )


@router.get("/market/demand", response_model=MarketDemandBoardOut)
def market_demand(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    return MarketDemandBoardOut(**build_demand_themes(db, ctx.workspace_id))


@router.get("/market/demand/themes/{theme_id:path}", response_model=MarketDemandThemeOut)
def market_demand_theme(
    theme_id: str,
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    theme = get_demand_theme(db, ctx.workspace_id, theme_id)
    if not theme:
        raise HTTPException(404, "Theme not found")
    return MarketDemandThemeOut(**{k: v for k, v in theme.items() if k != "taxonomy_version"})


@router.get("/market/map", response_model=MarketMapOut)
def market_map(
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(get_workspace_context),
):
    payload = build_map_board(db, ctx.workspace_id)
    return MarketMapOut(
        rows=[MarketMapRowOut(**r) for r in payload["rows"]],
        taxonomy_version=payload["taxonomy_version"],
        note=payload["note"],
    )
