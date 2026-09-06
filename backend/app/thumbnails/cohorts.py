from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.content.cohorts import COHORT_KEYS, CohortKey, cohort_key_for_bucket, median, mode_with_share
from app.models import ThumbnailAnalysis, ThumbnailAsset, VideoPerformanceMetric
from app.thumbnails.extract import PROMPT_VERSION
from app.thumbnails.pipeline import list_eligible_videos, thumbnail_model

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return set(_TOKEN_RE.findall(text.lower()))


def token_overlap(title: str | None, visible_text: str | None) -> float:
    """Jaccard(tokens(title), tokens(visible_text)). Empty text → 0."""
    a = tokenize(title)
    b = tokenize(visible_text)
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    if union == 0:
        return 0.0
    return inter / union


def _rate(rows: list[dict[str, Any]], key: str) -> float | None:
    n = len(rows)
    if n == 0:
        return None
    return sum(1 for r in rows if r.get(key)) / n


def summarize_thumb_cohort(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "face_rate": None,
            "logo_rate": None,
            "number_rate": None,
            "currency_rate": None,
            "median_text_words": None,
            "top_text_density": None,
            "top_text_density_share": None,
            "top_archetype": None,
            "top_archetype_share": None,
            "top_layout": None,
            "top_layout_share": None,
            "top_emotion": None,
            "top_emotion_share": None,
            "conflict_rate": None,
            "top_title_rel": None,
            "top_title_rel_share": None,
            "median_overlap": None,
            "videos": [],
        }

    words = [float(r["text_word_count"]) for r in rows if r.get("text_word_count") is not None]
    overlaps = [float(r["overlap_score"]) for r in rows if r.get("overlap_score") is not None]
    dens = [str(r["text_density"]) for r in rows if r.get("text_density")]
    arches = [str(r["primary_archetype"]) for r in rows if r.get("primary_archetype")]
    layouts = [str(r["layout"]) for r in rows if r.get("layout")]
    emotions = [str(r["primary_emotion"]) for r in rows if r.get("primary_emotion")]
    rels = [str(r["title_thumb_relationship"]) for r in rows if r.get("title_thumb_relationship")]
    top_d, share_d = mode_with_share(dens)
    top_a, share_a = mode_with_share(arches)
    top_l, share_l = mode_with_share(layouts)
    top_e, share_e = mode_with_share(emotions)
    top_r, share_r = mode_with_share(rels)
    conflict = sum(1 for r in rows if (r.get("visual_conflict") or "none") != "none") / n

    return {
        "n": n,
        "face_rate": _rate(rows, "face_present"),
        "logo_rate": _rate(rows, "logo_present"),
        "number_rate": _rate(rows, "numbers_present"),
        "currency_rate": _rate(rows, "currency_present"),
        "median_text_words": median(words),
        "top_text_density": top_d,
        "top_text_density_share": share_d,
        "top_archetype": top_a,
        "top_archetype_share": share_a,
        "top_layout": top_l,
        "top_layout_share": share_l,
        "top_emotion": top_e,
        "top_emotion_share": share_e,
        "conflict_rate": conflict,
        "top_title_rel": top_r,
        "top_title_rel_share": share_r,
        "median_overlap": median(overlaps),
        "videos": list(rows),
    }


def build_thumbnails_board(db: Session, channel_id: str) -> dict[str, Any]:
    settings = get_settings()
    model = thumbnail_model(settings)
    eligible = list_eligible_videos(db, channel_id)
    empty = {k: summarize_thumb_cohort([]) for k in COHORT_KEYS}
    if not eligible:
        return {
            "channel_id": channel_id,
            "prompt_version": PROMPT_VERSION,
            "model": model,
            "cohorts": empty,
        }

    ids = [v.id for v in eligible]
    assets = {
        a.video_id: a
        for a in db.query(ThumbnailAsset)
        .filter(
            ThumbnailAsset.channel_id == channel_id,
            ThumbnailAsset.is_current.is_(True),
            ThumbnailAsset.status == "stored",
            ThumbnailAsset.video_id.in_(ids),
        )
        .all()
    }
    analyses = (
        db.query(ThumbnailAnalysis)
        .filter(
            ThumbnailAnalysis.channel_id == channel_id,
            ThumbnailAnalysis.status == "completed",
            ThumbnailAnalysis.prompt_version == PROMPT_VERSION,
            ThumbnailAnalysis.model == model,
            ThumbnailAnalysis.video_id.in_(ids),
        )
        .order_by(ThumbnailAnalysis.created_at.desc())
        .all()
    )
    # latest completed analysis per image_hash (cache identity)
    by_hash: dict[str, ThumbnailAnalysis] = {}
    for a in analyses:
        by_hash.setdefault(a.image_hash, a)

    perfs = {
        p.video_id: p
        for p in db.query(VideoPerformanceMetric)
        .filter(
            VideoPerformanceMetric.video_id.in_(ids),
            VideoPerformanceMetric.reference_group == "all_longform",
            VideoPerformanceMetric.calculation_version == settings.calculation_version,
        )
        .all()
    }

    buckets: dict[CohortKey, list[dict[str, Any]]] = {k: [] for k in COHORT_KEYS}
    for video in eligible:
        asset = assets.get(video.id)
        if not asset:
            continue
        analysis = by_hash.get(asset.image_hash)
        if not analysis:
            continue
        # ensure analysis matches this asset when possible
        if analysis.asset_id != asset.id and analysis.image_hash != asset.image_hash:
            continue
        perf = perfs.get(video.id)
        key = cohort_key_for_bucket(perf.performance_bucket if perf else None)
        if key is None:
            continue
        overlap = token_overlap(video.title, analysis.visible_text)
        buckets[key].append(
            {
                "id": video.id,
                "title": video.title,
                "relative_performance": float(perf.relative_performance)
                if perf and perf.relative_performance is not None
                else None,
                "performance_bucket": perf.performance_bucket if perf else None,
                "asset_id": asset.id,
                "face_present": bool(analysis.face_present),
                "logo_present": bool(analysis.logo_present),
                "numbers_present": bool(analysis.numbers_present),
                "currency_present": bool(analysis.currency_present),
                "text_word_count": int(analysis.text_word_count or 0),
                "text_density": analysis.text_density,
                "primary_archetype": analysis.primary_archetype,
                "layout": analysis.layout,
                "primary_emotion": analysis.primary_emotion,
                "visual_conflict": analysis.visual_conflict,
                "title_thumb_relationship": analysis.title_thumb_relationship,
                "overlap_score": overlap,
                "visible_text": analysis.visible_text,
            }
        )

    return {
        "channel_id": channel_id,
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "cohorts": {k: summarize_thumb_cohort(buckets[k]) for k in COHORT_KEYS},
    }
