from __future__ import annotations

import json
import socket
from typing import Any, Protocol

import httpx
from sqlalchemy.orm import Session

from app.comments.classify_pipeline import estimate_cost_usd
from app.comments.claude import ClaudeError
from app.config import Settings, get_settings
from app.ingestion.persist import new_id, now_utc
from app.logging import get_logger
from app.models import (
    IngestionJob,
    ProviderRun,
    ThumbnailAnalysis,
    ThumbnailAsset,
    Video,
    VideoPerformanceMetric,
)
from app.thumbnails.acquire import (
    ACTIVE_JOB,
    CLEARED_JOB,
    ENQUEUE_MAX,
    JOB_TYPE,
    SETTLED_JOB,
    SOURCE,
    cdn_fallback_urls,
    image_hash,
    parse_image_meta,
    pick_cohort15,
)
from app.thumbnails.extract import (
    ANALYZE_JOB_TYPE,
    ANALYSIS_VERSION,
    PROMPT_VERSION,
    build_extract_prompt,
    media_type_for_format,
    normalize_extract,
    parse_extract_response,
)

log = get_logger("thumbnails.pipeline")

THUMBNAIL_JOB_TYPES = (JOB_TYPE, ANALYZE_JOB_TYPE)


class ClaudeVisionCompleter(Protocol):
    def complete_json_with_image(
        self,
        *,
        system: str,
        user: str,
        model: str,
        image_bytes: bytes,
        media_type: str,
    ) -> tuple[str, dict[str, int]]: ...

_DOWNLOAD_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; yt-intel/0.1; thumbnail-acquire)",
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": "https://www.youtube.com/",
}


def _force_ipv4_getaddrinfo() -> None:
    """Prefer IPv4 — some macOS/IPv6 paths hang forever to i.ytimg.com."""
    if getattr(socket, "_ytintel_ipv4_patched", False):
        return
    _orig = socket.getaddrinfo

    def _ipv4_first(host, port, family=0, type=0, proto=0, flags=0):  # noqa: A002
        infos = _orig(host, port, family, type, proto, flags)
        v4 = [i for i in infos if i[0] == socket.AF_INET]
        return v4 or infos

    socket.getaddrinfo = _ipv4_first  # type: ignore[assignment]
    socket._ytintel_ipv4_patched = True  # type: ignore[attr-defined]


def existing_open_job(
    db: Session, youtube_video_id: str, *, job_type: str = JOB_TYPE
) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.job_type == job_type,
            IngestionJob.input_ref == youtube_video_id,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .first()
    )


def current_asset(db: Session, video_id: str) -> ThumbnailAsset | None:
    return (
        db.query(ThumbnailAsset)
        .filter_by(video_id=video_id, is_current=True, status="stored")
        .one_or_none()
    )


def list_eligible_videos(db: Session, channel_id: str) -> list[Video]:
    return (
        db.query(Video)
        .filter(
            Video.channel_id == channel_id,
            Video.content_format == "long_form",
            Video.thumbnail_url.isnot(None),
            Video.thumbnail_url != "",
        )
        .order_by(Video.published_at.desc())
        .all()
    )



def _ws_for_video(db: Session, video: Video) -> str:
    from app.models import Channel
    ch = db.get(Channel, video.channel_id)
    if not ch:
        raise ValueError(f"channel missing for video {video.id}")
    return ch.workspace_id

def enqueue_fetch_job(db: Session, video: Video, *, force: bool = False) -> IngestionJob | None:
    if not video.thumbnail_url:
        return None
    if video.content_format != "long_form":
        return None
    if existing_open_job(db, video.youtube_video_id):
        return None
    if not force and current_asset(db, video.id) is not None:
        return None
    job = IngestionJob(
        id=new_id(),
        job_type=JOB_TYPE,
        status="pending",
        channel_id=video.channel_id,
        workspace_id=_ws_for_video(db, video),
        input_ref=video.youtube_video_id,
        provider="internal",
        progress={
            "stage": "queued",
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
        },
    )
    db.add(job)
    db.flush()
    return job


def enqueue_for_videos(
    db: Session,
    channel_id: str,
    video_ids: list[str],
    *,
    force: bool = False,
) -> list[IngestionJob]:
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.id.in_(video_ids))
        .order_by(Video.published_at.desc())
        .all()
    )
    by_id = {v.id: v for v in videos}
    jobs: list[IngestionJob] = []
    for vid in video_ids:
        video = by_id.get(vid)
        if not video:
            continue
        job = enqueue_fetch_job(db, video, force=force)
        if job:
            jobs.append(job)
        if len(jobs) >= ENQUEUE_MAX:
            break
    db.commit()
    log.info("thumbnail_jobs_enqueued", channel_id=channel_id, count=len(jobs), force=force)
    return jobs


def cohort15_video_ids(db: Session, channel_id: str) -> list[str]:
    """Pick up to 15 among eligible videos that still need a stored thumbnail."""
    settings = get_settings()
    eligible = list_eligible_videos(db, channel_id)
    if not eligible:
        return []
    stored_ids = {
        a.video_id
        for a in db.query(ThumbnailAsset.video_id)
        .filter(
            ThumbnailAsset.channel_id == channel_id,
            ThumbnailAsset.is_current.is_(True),
            ThumbnailAsset.status == "stored",
        )
        .all()
    }
    missing = [v for v in eligible if v.id not in stored_ids]
    if not missing:
        return []
    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_([v.id for v in missing]),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    rows = [
        {
            "id": v.id,
            "performance_bucket": (perfs[v.id].performance_bucket if v.id in perfs else None),
            "relative_performance": (perfs[v.id].relative_performance if v.id in perfs else None),
        }
        for v in missing
    ]
    return pick_cohort15(rows)


def list_fetch_jobs(db: Session, channel_id: str, *, limit: int = 40) -> list[IngestionJob]:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type.in_(THUMBNAIL_JOB_TYPES),
            IngestionJob.status != CLEARED_JOB,
        )
        .order_by(IngestionJob.created_at.desc())
        .limit(limit)
        .all()
    )


def clear_settled_jobs(db: Session, channel_id: str) -> int:
    """Clear completed/failed thumbnail jobs (fetch + analyze). Leaves live jobs alone."""
    rows = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type.in_(THUMBNAIL_JOB_TYPES),
            IngestionJob.status.in_(SETTLED_JOB),
        )
        .all()
    )
    for job in rows:
        job.status = CLEARED_JOB
    db.commit()
    log.info("thumbnail_jobs_cleared", channel_id=channel_id, count=len(rows))
    return len(rows)


def open_jobs_by_video_id(
    db: Session, channel_id: str, *, job_type: str = JOB_TYPE
) -> dict[str, IngestionJob]:
    jobs = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type == job_type,
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .all()
    )
    out: dict[str, IngestionJob] = {}
    for job in jobs:
        vid = (job.progress or {}).get("video_id")
        if isinstance(vid, str) and vid:
            out[vid] = job
    return out


def thumbnail_model(settings: Settings | None = None) -> str:
    s = settings or get_settings()
    return (s.anthropic_thumbnail_model or "").strip() or s.anthropic_model


def completed_analysis_for_hash(
    db: Session,
    image_hash: str,
    *,
    prompt_version: str = PROMPT_VERSION,
    model: str,
) -> ThumbnailAnalysis | None:
    return (
        db.query(ThumbnailAnalysis)
        .filter(
            ThumbnailAnalysis.image_hash == image_hash,
            ThumbnailAnalysis.prompt_version == prompt_version,
            ThumbnailAnalysis.model == model,
            ThumbnailAnalysis.status == "completed",
        )
        .order_by(ThumbnailAnalysis.created_at.desc())
        .first()
    )


def ui_asset_status(
    *,
    asset: ThumbnailAsset | None,
    open_job: IngestionJob | None,
    analysis: ThumbnailAnalysis | None = None,
    open_analyze_job: IngestionJob | None = None,
) -> str:
    if open_analyze_job:
        return open_analyze_job.status if open_analyze_job.status in ACTIVE_JOB else "pending"
    if open_job:
        return open_job.status if open_job.status in ACTIVE_JOB else "pending"
    if analysis and analysis.status == "completed":
        return "analyzed"
    if analysis and analysis.status == "failed":
        return "failed"
    if asset and asset.status == "stored":
        return "stored"
    if asset and asset.status in {"failed", "unavailable"}:
        return asset.status
    return "missing"


def coverage_for_channel(db: Session, channel_id: str) -> dict[str, Any]:
    settings = get_settings()
    model = thumbnail_model(settings)
    eligible = list_eligible_videos(db, channel_id)
    eligible_ids = [v.id for v in eligible]
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(
            ThumbnailAsset.channel_id == channel_id,
            ThumbnailAsset.is_current.is_(True),
        )
        .all()
    }
    stored = 0
    failed = 0
    unavailable = 0
    analyzed = 0
    for vid in eligible_ids:
        a = assets.get(vid)
        if not a:
            continue
        if a.status == "stored":
            stored += 1
            hit = completed_analysis_for_hash(db, a.image_hash, model=model)
            if hit:
                analyzed += 1
        elif a.status == "failed":
            failed += 1
        elif a.status == "unavailable":
            unavailable += 1
    pending = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.channel_id == channel_id,
            IngestionJob.job_type.in_(THUMBNAIL_JOB_TYPES),
            IngestionJob.status.in_(ACTIVE_JOB),
        )
        .count()
    )
    missing = len(eligible_ids) - stored
    if missing < 0:
        missing = 0
    return {
        "eligible": len(eligible),
        "stored": stored,
        "analyzed": analyzed,
        "missing": missing,
        "failed": failed,
        "unavailable": unavailable,
        "pending": pending,
    }


def enqueue_analyze_job(db: Session, video: Video, *, force: bool = False) -> IngestionJob | None:
    if video.content_format != "long_form":
        return None
    asset = current_asset(db, video.id)
    if not asset:
        return None
    if existing_open_job(db, video.youtube_video_id, job_type=ANALYZE_JOB_TYPE):
        return None
    model = thumbnail_model()
    if not force and completed_analysis_for_hash(db, asset.image_hash, model=model):
        return None
    job = IngestionJob(
        id=new_id(),
        job_type=ANALYZE_JOB_TYPE,
        status="pending",
        channel_id=video.channel_id,
        workspace_id=_ws_for_video(db, video),
        input_ref=video.youtube_video_id,
        provider="anthropic",
        progress={
            "stage": "queued",
            "video_id": video.id,
            "youtube_video_id": video.youtube_video_id,
            "asset_id": asset.id,
            "force": force,
            "prompt_version": PROMPT_VERSION,
            "model": model,
        },
    )
    db.add(job)
    db.flush()
    return job


def enqueue_analyze_for_videos(
    db: Session,
    channel_id: str,
    video_ids: list[str],
    *,
    force: bool = False,
) -> list[IngestionJob]:
    videos = (
        db.query(Video)
        .filter(Video.channel_id == channel_id, Video.id.in_(video_ids))
        .order_by(Video.published_at.desc())
        .all()
    )
    by_id = {v.id: v for v in videos}
    jobs: list[IngestionJob] = []
    for vid in video_ids:
        video = by_id.get(vid)
        if not video:
            continue
        job = enqueue_analyze_job(db, video, force=force)
        if job:
            jobs.append(job)
        if len(jobs) >= ENQUEUE_MAX:
            break
    db.commit()
    log.info(
        "thumbnail_analyze_jobs_enqueued",
        channel_id=channel_id,
        count=len(jobs),
        force=force,
    )
    return jobs


def analyze_cohort15_video_ids(db: Session, channel_id: str) -> list[str]:
    """Pick up to 15 stored assets that still need analysis for current prompt/model."""
    settings = get_settings()
    model = thumbnail_model(settings)
    eligible = list_eligible_videos(db, channel_id)
    if not eligible:
        return []
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(
            ThumbnailAsset.channel_id == channel_id,
            ThumbnailAsset.is_current.is_(True),
            ThumbnailAsset.status == "stored",
        )
        .all()
    }
    need: list[Video] = []
    for v in eligible:
        asset = assets.get(v.id)
        if not asset:
            continue
        if completed_analysis_for_hash(db, asset.image_hash, model=model):
            continue
        need.append(v)
    if not need:
        return []
    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_([v.id for v in need]),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }
    rows = [
        {
            "id": v.id,
            "performance_bucket": (perfs[v.id].performance_bucket if v.id in perfs else None),
            "relative_performance": (perfs[v.id].relative_performance if v.id in perfs else None),
        }
        for v in need
    ]
    return pick_cohort15(rows)


def analyze_one(
    db: Session,
    job: IngestionJob,
    *,
    client: ClaudeVisionCompleter,
    settings: Settings | None = None,
) -> None:
    settings = settings or get_settings()
    model = thumbnail_model(settings)
    force = bool((job.progress or {}).get("force"))
    video = (
        db.query(Video)
        .filter_by(youtube_video_id=job.input_ref, channel_id=job.channel_id)
        .one_or_none()
    )
    if not video:
        job.status = "failed"
        job.error = "Video not found"
        db.commit()
        return

    asset = current_asset(db, video.id)
    if not asset:
        job.status = "failed"
        job.error = "No stored thumbnail asset"
        db.commit()
        return

    progress = dict(job.progress or {})
    progress["stage"] = "analyzing"
    progress["video_id"] = video.id
    progress["asset_id"] = asset.id
    job.progress = progress
    db.commit()

    existing = completed_analysis_for_hash(db, asset.image_hash, model=model)
    if existing and not force:
        job.status = "completed"
        job.skipped_count = 1
        job.item_count = 0
        job.error = None
        job.finished_at = now_utc()
        progress = dict(job.progress or {})
        progress["stage"] = "skipped"
        progress["analysis_id"] = existing.id
        job.progress = progress
        db.commit()
        log.info("thumbnail_analyze_skipped", video_id=video.id, hash=asset.image_hash[:12])
        return

    system, user = build_extract_prompt(title=video.title or "")
    media_type = media_type_for_format(asset.file_format)
    started = now_utc()
    try:
        raw_text, usage = client.complete_json_with_image(
            system=system,
            user=user,
            model=model,
            image_bytes=bytes(asset.image_bytes),
            media_type=media_type,
        )
        parsed = parse_extract_response(raw_text)
        norm = normalize_extract(parsed)
    except (ClaudeError, ValueError, json.JSONDecodeError, TypeError) as exc:
        job.status = "failed"
        job.error = str(exc)[:500]
        job.finished_at = now_utc()
        progress = dict(job.progress or {})
        progress["stage"] = "failed"
        job.progress = progress
        db.add(
            ThumbnailAnalysis(
                id=new_id(),
                video_id=video.id,
                channel_id=video.channel_id,
                asset_id=asset.id,
                image_hash=asset.image_hash,
                analysis_version=ANALYSIS_VERSION,
                prompt_version=PROMPT_VERSION,
                model=model,
                status="failed",
                primary_subject="other",
                layout="other",
                visual_conflict="none",
                primary_emotion="other",
                primary_archetype="other",
                title_thumb_relationship="other",
                error=str(exc)[:500],
            )
        )
        db.commit()
        log.info("thumbnail_analyze_failed", video_id=video.id, error=str(exc)[:120])
        return

    input_tokens = int(usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or 0)
    cost = estimate_cost_usd(input_tokens, output_tokens)
    analysis = ThumbnailAnalysis(
        id=new_id(),
        video_id=video.id,
        channel_id=video.channel_id,
        asset_id=asset.id,
        image_hash=asset.image_hash,
        analysis_version=ANALYSIS_VERSION,
        prompt_version=PROMPT_VERSION,
        model=model,
        status="completed",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        visible_text=norm["visible_text"],
        text_word_count=norm["text_word_count"],
        text_char_count=norm["text_char_count"],
        text_density=norm["text_density"],
        numbers_present=norm["numbers_present"],
        currency_present=norm["currency_present"],
        percent_present=norm["percent_present"],
        face_present=norm["face_present"],
        face_count=norm["face_count"],
        logo_present=norm["logo_present"],
        brand_count=norm["brand_count"],
        primary_brands_json=json.dumps(norm["primary_brands"]),
        primary_subject=norm["primary_subject"],
        secondary_subjects_json=json.dumps(norm["secondary_subjects"]),
        layout=norm["layout"],
        split_screen=norm["split_screen"],
        visual_conflict=norm["visual_conflict"],
        primary_emotion=norm["primary_emotion"],
        secondary_emotions_json=json.dumps(norm["secondary_emotions"]),
        primary_archetype=norm["primary_archetype"],
        secondary_archetype=norm["secondary_archetype"],
        title_thumb_relationship=norm["title_thumb_relationship"],
        confidence=norm["confidence"],
        evidence_notes=norm["evidence_notes"],
        raw_json=raw_text[:20000],
        error=None,
    )
    db.add(analysis)
    elapsed = max(0.0, (now_utc() - started).total_seconds())
    db.add(
        ProviderRun(
            id=new_id(),
            provider="anthropic",
            actor_id=model,
            videos_requested=1,
            videos_successful=1,
            videos_failed=0,
            runtime_seconds=elapsed,
            estimated_cost_usd=cost,
            retrieved_at=now_utc(),
            provider_run_id=None,
            ingestion_job_id=job.id,
            extra={
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "analysis_id": analysis.id,
                "prompt_version": PROMPT_VERSION,
            },
        )
    )
    job.status = "completed"
    job.error = None
    job.item_count = 1
    job.skipped_count = 0
    job.finished_at = now_utc()
    progress = dict(job.progress or {})
    progress["stage"] = "done"
    progress["analysis_id"] = analysis.id
    progress["input_tokens"] = input_tokens
    progress["output_tokens"] = output_tokens
    progress["cost_usd"] = cost
    job.progress = progress
    db.commit()
    log.info(
        "thumbnail_analyzed",
        video_id=video.id,
        analysis_id=analysis.id,
        cost_usd=cost,
    )



def _try_download(client: httpx.Client, url: str) -> tuple[bytes, str] | None:
    try:
        resp = client.get(
            url,
            follow_redirects=True,
            timeout=httpx.Timeout(5.0, connect=2.0),
            headers=_DOWNLOAD_HEADERS,
        )
    except httpx.HTTPError as exc:
        log.info("thumbnail_download_miss", url=url, error=type(exc).__name__)
        return None
    if resp.status_code != 200 or not resp.content:
        return None
    ctype = (resp.headers.get("content-type") or "").lower()
    body = bytes(resp.content)
    if ctype.startswith("image/") or _looks_like_image(body):
        try:
            parse_image_meta(body)
        except ValueError:
            return None
        return body, url
    return None


def _looks_like_image(data: bytes) -> bool:
    if len(data) < 4:
        return False
    if data[:3] == b"\xff\xd8\xff":
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def fetch_one(
    db: Session,
    job: IngestionJob,
    *,
    client: httpx.Client | None = None,
    settings: Settings | None = None,
) -> None:
    _ = settings or get_settings()
    video = (
        db.query(Video)
        .filter_by(youtube_video_id=job.input_ref, channel_id=job.channel_id)
        .one_or_none()
    )
    if not video:
        job.status = "failed"
        job.error = "Video not found"
        db.commit()
        return

    progress = dict(job.progress or {})
    progress["stage"] = "fetching"
    progress["video_id"] = video.id
    job.progress = progress
    db.commit()

    urls = cdn_fallback_urls(video.youtube_video_id, video.thumbnail_url)
    own_client = client is None
    if own_client:
        _force_ipv4_getaddrinfo()
    http = client or httpx.Client(
        timeout=httpx.Timeout(5.0, connect=2.0),
        headers=_DOWNLOAD_HEADERS,
        follow_redirects=True,
    )
    try:
        downloaded: tuple[bytes, str] | None = None
        for url in urls:
            downloaded = _try_download(http, url)
            if downloaded:
                break
        if not downloaded:
            job.status = "failed"
            job.error = (
                "Thumbnail CDN unreachable from this machine "
                "(ConnectTimeout to i.ytimg.com). Check VPN/firewall; browser cache may still show images."
            )
            progress = dict(job.progress or {})
            progress["stage"] = "unavailable"
            job.progress = progress
            db.commit()
            return

        body, used_url = downloaded
        dig = image_hash(body)
        width, height, fmt = parse_image_meta(body)
        existing = current_asset(db, video.id)
        if existing and existing.image_hash == dig:
            progress = dict(job.progress or {})
            progress["stage"] = "skipped"
            progress["skipped_count"] = 1
            progress["asset_id"] = existing.id
            job.progress = progress
            job.status = "completed"
            job.error = None
            db.commit()
            log.info("thumbnail_fetch_skipped", video_id=video.id, hash=dig[:12])
            return

        prior = (
            db.query(ThumbnailAsset)
            .filter_by(video_id=video.id, is_current=True)
            .one_or_none()
        )
        next_version = 1
        if prior:
            next_version = int(prior.version or 1) + 1
            prior.is_current = False

        asset = ThumbnailAsset(
            id=new_id(),
            video_id=video.id,
            channel_id=video.channel_id,
            source_url=used_url,
            image_bytes=body,
            width=width,
            height=height,
            file_format=fmt,
            file_size=len(body),
            image_hash=dig,
            retrieved_at=now_utc(),
            source=SOURCE,
            status="stored",
            error=None,
            is_current=True,
            version=next_version,
            created_at=now_utc(),
        )
        db.add(asset)
        progress = dict(job.progress or {})
        progress["stage"] = "stored"
        progress["asset_id"] = asset.id
        progress["image_hash"] = dig
        progress["version"] = next_version
        job.progress = progress
        job.status = "completed"
        job.error = None
        db.commit()
        log.info(
            "thumbnail_stored",
            video_id=video.id,
            asset_id=asset.id,
            version=next_version,
            bytes=len(body),
        )
    finally:
        if own_client:
            http.close()
