"""Discovery run pipeline + job handler (Postgres ingestion_jobs)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.auth.caps import assert_can_enqueue_job, assert_can_spend_youtube_quota
from app.config import get_settings
from app.discovery.constants import (
    MAX_CANDIDATES_PER_RUN,
    NEWS_RESULTS_PER_QUERY,
    RELEVANCE_ACCEPT_THRESHOLD,
    SOURCE_DATAFORSEO,
    STATUS_ACTIVE,
    STATUS_SUPERSEDED,
    YOUTUBE_RESULTS_PER_QUERY,
)
from app.discovery.dataforseo import (
    DataForSEOClient,
    DataForSEOError,
    DataForSEOUnavailable,
    dataforseo_configured,
)
from app.discovery.dedupe import cluster_items
from app.discovery.normalize import normalize_news_items, normalize_youtube_items
from app.discovery.seeds import build_seed_queries
from app.discovery.youtube import discover_external_youtube
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import DiscoveryCandidate, IngestionJob
from app.opportunity.fit import novelty_vs_titles
from app.opportunity.generate import _recent_titles
from app.services.youtube.client import YouTubeAPIError, YouTubeClient

log = get_logger("discovery.pipeline")


def include_dataforseo_enabled(progress: dict[str, Any] | None) -> bool:
    """Per-run opt-in for DataForSEO. Default off unless explicitly true."""
    if not progress:
        return False
    return bool(progress.get("include_dataforseo"))


def enqueue_discovery(
    db: Session,
    workspace_id: str,
    *,
    include_dataforseo: bool = False,
) -> IngestionJob:
    assert_can_enqueue_job(db, workspace_id)
    # search.list is expensive (~100 units); block when workspace/project quota is exhausted
    assert_can_spend_youtube_quota(db, workspace_id)
    job = IngestionJob(
        id=new_id(),
        job_type="run_discovery",
        status="pending",
        workspace_id=workspace_id,
        channel_id=None,
        input_ref="discovery",
        provider="discovery",
        progress={
            "stage": "queued",
            "include_dataforseo": bool(include_dataforseo),
        },
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def run_discovery_job(db: Session, job: IngestionJob) -> None:
    settings = get_settings()
    job.status = "running"
    job.started_at = job.started_at or now_utc()
    job.attempts = int(job.attempts or 0) + 1
    progress: dict[str, Any] = dict(job.progress or {})
    include_dfs = include_dataforseo_enabled(progress)
    progress["include_dataforseo"] = include_dfs
    progress["stage"] = "running"
    progress["worker_pid"] = progress.get("worker_pid")
    job.progress = progress
    db.commit()

    workspace_id = job.workspace_id
    errors: list[str] = []
    raw_items: list[dict[str, Any]] = []
    rising_by_topic: dict[str, bool] = {}
    trend_payload: dict[str, Any] | None = None
    search_volume: list[dict[str, Any]] = []

    seeds = build_seed_queries(db, workspace_id)
    progress["seeds"] = seeds
    if not seeds:
        progress["seed_warning"] = (
            "No usable Market demand themes for seeds. "
            "Ingest competitors, fetch/classify/cluster comments, then re-run Discovery."
        )
        errors.append("seeds: no usable Market demand themes")
    job.progress = progress
    db.commit()

    # --- YouTube external search ---
    yt_client = YouTubeClient()
    try:
        if not settings.youtube_api_key:
            errors.append("youtube: YOUTUBE_API_KEY is not set")
            progress["youtube"] = "unavailable"
        else:
            yt_raw = discover_external_youtube(
                db,
                workspace_id,
                seeds,
                client=yt_client,
                job_id=job.id,
                max_per_query=YOUTUBE_RESULTS_PER_QUERY,
            )
            yt_items = normalize_youtube_items(yt_raw, threshold=RELEVANCE_ACCEPT_THRESHOLD)
            raw_items.extend(yt_items)
            progress["youtube"] = {
                "raw": len(yt_raw),
                "accepted": len(yt_items),
                "quota_calls": len(yt_client.calls),
            }
    except YouTubeAPIError as exc:
        errors.append(f"youtube: {exc}")
        progress["youtube"] = {"error": str(exc)}
    except Exception as exc:
        log.exception("youtube_discovery_failed")
        errors.append(f"youtube: {exc}")
        progress["youtube"] = {"error": str(exc)}
    finally:
        yt_client.close()

    job.progress = {**progress, "stage": "dataforseo"}
    db.commit()

    # --- DataForSEO (opt-in per run) ---
    if not include_dfs:
        progress["dataforseo"] = "skipped"
    elif not dataforseo_configured(settings):
        progress["dataforseo"] = "unavailable"
    else:
        dfs = DataForSEOClient(settings=settings)
        try:
            news_accepted = 0
            news_raw_n = 0
            for seed in seeds:
                try:
                    news = dfs.google_news(seed, depth=NEWS_RESULTS_PER_QUERY)
                    news_raw_n += len(news)
                    accepted = normalize_news_items(
                        news, query=seed, threshold=RELEVANCE_ACCEPT_THRESHOLD
                    )
                    news_accepted += len(accepted)
                    raw_items.extend(accepted)
                except DataForSEOError as exc:
                    errors.append(f"dataforseo news ({seed}): {exc}")

            # Trends on first seed only (cost control)
            try:
                trend_payload = dfs.google_trends(seeds[:1], time_range="past_7_days")
                if trend_payload.get("rising") is True:
                    for kw in trend_payload.get("keywords") or []:
                        rising_by_topic[str(kw).lower()] = True
                    for q in trend_payload.get("related_queries") or []:
                        rising_by_topic[str(q).lower()] = True
                # Mark matching items
                rising_terms = {t.lower() for t in rising_by_topic}
                for item in raw_items:
                    blob = f"{item.get('title') or ''} {item.get('query') or ''}".lower()
                    if any(t in blob for t in rising_terms if len(t) > 3):
                        item["trend_rising"] = True
            except DataForSEOError as exc:
                errors.append(f"dataforseo trends: {exc}")

            # Optional search-volume validation for seeds (soft-fail; not required)
            try:
                search_volume = dfs.search_volume(seeds[:5])
            except DataForSEOError as exc:
                progress["search_volume_warning"] = str(exc)[:300]
                log.warning("dataforseo_search_volume_skipped", error=str(exc))

            progress["dataforseo"] = {
                "news_raw": news_raw_n,
                "news_accepted": news_accepted,
                "trends": bool(trend_payload),
                "search_volume_n": len(search_volume),
                "calls": len(dfs.calls),
            }
        except DataForSEOUnavailable as exc:
            progress["dataforseo"] = "unavailable"
            errors.append(str(exc))
        except Exception as exc:
            log.exception("dataforseo_discovery_failed")
            errors.append(f"dataforseo: {exc}")
            progress["dataforseo"] = {"error": str(exc)}
        finally:
            dfs.close()

    job.progress = {**progress, "stage": "cluster"}
    db.commit()

    # Attach lightweight trend flag without embeddings for V1 cost control
    clustered = cluster_items(raw_items, rising_by_topic=rising_by_topic)
    recent_titles = _recent_titles(db, workspace_id)
    for c in clustered:
        c["novelty_score"] = novelty_vs_titles(c.get("title"), recent_titles)
        if trend_payload:
            c["trend_json"] = {
                "keywords": trend_payload.get("keywords"),
                "rising": trend_payload.get("rising"),
                "related_queries": (trend_payload.get("related_queries") or [])[:10],
                "related_topics": (trend_payload.get("related_topics") or [])[:10],
                "search_volume": search_volume[:10],
            }
        else:
            c["trend_json"] = {"search_volume": search_volume[:10]} if search_volume else None

    clustered = sorted(
        clustered,
        key=lambda c: (c.get("relevance_score") or 0, c.get("novelty_score") or 0),
        reverse=True,
    )[:MAX_CANDIDATES_PER_RUN]

    upserted = upsert_discovery_candidates(db, workspace_id, clustered)
    progress["candidates_upserted"] = upserted
    progress["candidates_built"] = len(clustered)
    progress["errors"] = errors
    job.item_count = upserted
    job.skipped_count = max(0, len(raw_items) - len(clustered))
    if errors and upserted == 0 and not clustered:
        # Failed run — keep previous candidate list intact
        progress["candidates_superseded"] = 0
        progress["stage"] = "done"
        job.progress = progress
        job.status = "failed"
        job.error = "; ".join(errors)[:2000]
    else:
        # Replace-on-run: hide previous active candidates not in this result set
        keep_keys = {c["canonical_key"] for c in clustered if c.get("canonical_key")}
        superseded = supersede_stale_discovery_candidates(db, workspace_id, keep_keys)
        progress["candidates_superseded"] = superseded
        progress["stage"] = "done"
        job.progress = progress
        if errors:
            job.status = "completed"
            job.error = None
            progress["provider_warnings"] = errors
            job.progress = progress
        else:
            job.status = "completed"
            job.error = None
    job.finished_at = now_utc()
    db.commit()


def upsert_discovery_candidates(
    db: Session,
    workspace_id: str,
    rows: list[dict[str, Any]],
) -> int:
    if not rows:
        return 0
    existing = (
        db.query(DiscoveryCandidate)
        .filter(DiscoveryCandidate.workspace_id == workspace_id)
        .all()
    )
    by_key = {e.canonical_key: e for e in existing}
    n = 0
    now = datetime.now(timezone.utc)
    for row in rows:
        key = row["canonical_key"]
        ent = by_key.get(key)
        if ent is None:
            ent = DiscoveryCandidate(
                id=new_id(),
                workspace_id=workspace_id,
                canonical_key=key,
                source_kind=row["source_kind"],
                title=row["title"],
                status=STATUS_ACTIVE,
                discovered_at=now,
            )
            db.add(ent)
            by_key[key] = ent
        ent.source_kind = row["source_kind"]
        ent.title = row["title"]
        ent.topic = row.get("topic")
        ent.angle = row.get("angle")
        ent.summary = row.get("summary")
        ent.why_now = row.get("why_now")
        ent.economic_mechanism = row.get("economic_mechanism")
        ent.content_type = row.get("content_type") or "timely"
        ent.evidence_json = row.get("evidence_json") or []
        ent.trend_json = row.get("trend_json")
        ent.metadata_json = row.get("metadata_json") or {}
        ent.published_at = row.get("published_at")
        ent.relevance_score = row.get("relevance_score")
        ent.novelty_score = row.get("novelty_score")
        ent.embedding = row.get("embedding")
        if ent.status != "rejected":
            ent.status = STATUS_ACTIVE
        n += 1
    db.flush()
    return n


def supersede_stale_discovery_candidates(
    db: Session,
    workspace_id: str,
    keep_keys: set[str],
) -> int:
    """Mark previously active candidates not in this run as superseded (replace-on-run).

    Rejected candidates are left alone. Superseded rows can become active again if
    rediscovered on a later run (upsert reactivates non-rejected rows).
    """
    q = db.query(DiscoveryCandidate).filter(
        DiscoveryCandidate.workspace_id == workspace_id,
        DiscoveryCandidate.status == STATUS_ACTIVE,
    )
    if keep_keys:
        q = q.filter(~DiscoveryCandidate.canonical_key.in_(keep_keys))
    rows = q.all()
    for row in rows:
        row.status = STATUS_SUPERSEDED
    if rows:
        db.flush()
    return len(rows)


def list_discovery_candidates(
    db: Session,
    workspace_id: str,
    *,
    content_type: str | None = None,
    source_kind: str | None = None,
    status: str = STATUS_ACTIVE,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[DiscoveryCandidate], int]:
    q = db.query(DiscoveryCandidate).filter(DiscoveryCandidate.workspace_id == workspace_id)
    if status:
        q = q.filter(DiscoveryCandidate.status == status)
    if content_type:
        q = q.filter(DiscoveryCandidate.content_type == content_type)
    if source_kind:
        q = q.filter(DiscoveryCandidate.source_kind == source_kind)
    total = q.count()
    rows = (
        q.order_by(
            DiscoveryCandidate.relevance_score.desc().nullslast(),
            DiscoveryCandidate.discovered_at.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return rows, total


def provider_status() -> dict[str, Any]:
    settings = get_settings()
    return {
        "youtube": bool(settings.youtube_api_key),
        "dataforseo": dataforseo_configured(settings),
        "dataforseo_endpoints": [
            SOURCE_DATAFORSEO + ":google_news",
            SOURCE_DATAFORSEO + ":google_trends",
            SOURCE_DATAFORSEO + ":search_volume",
        ],
    }
