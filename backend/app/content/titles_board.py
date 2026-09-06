from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.content.cohorts import COHORT_KEYS, CohortKey, cohort_key_for_bucket, median, mode_with_share
from app.content.pipeline import framework_model, is_structured, list_eligible_videos
from app.content.title_formulas import FORMULA_VERSION, alignment_for, classify_title
from app.metrics.titles import analyze_title
from app.models import ContentAnalysisRun, ContentStructureSummary, VideoPerformanceMetric


def summarize_titles_cohort(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "top_formula": None,
            "top_formula_share": None,
            "alignment_rate": None,
            "mismatch_n": 0,
            "median_title_words": None,
            "question_rate": None,
            "videos": [],
        }
    top, share = mode_with_share([str(r["formula"]) for r in rows])
    aligned = sum(1 for r in rows if r.get("alignment") == "aligned")
    mismatch_n = sum(1 for r in rows if r.get("alignment") == "mismatch")
    words = [float(r["title_word_count"]) for r in rows if r.get("title_word_count") is not None]
    q = sum(1 for r in rows if r.get("has_question") or r.get("formula") == "question")
    return {
        "n": n,
        "top_formula": top,
        "top_formula_share": share,
        "alignment_rate": aligned / n,
        "mismatch_n": mismatch_n,
        "median_title_words": median(words),
        "question_rate": q / n,
        "videos": list(rows),
    }


def build_titles_board(db: Session, channel_id: str) -> dict[str, Any]:
    settings = get_settings()
    model = framework_model(settings)
    eligible = list_eligible_videos(db, channel_id)
    if not eligible:
        empty = {k: summarize_titles_cohort([]) for k in COHORT_KEYS}
        return {
            "channel_id": channel_id,
            "formula_version": FORMULA_VERSION,
            "cohorts": empty,
        }

    ids = [v.id for v in eligible]
    runs = {
        r.video_id: r
        for r in db.query(ContentAnalysisRun)
        .filter(ContentAnalysisRun.channel_id == channel_id, ContentAnalysisRun.video_id.in_(ids))
        .all()
    }
    summaries = {
        s.video_id: s
        for s in db.query(ContentStructureSummary)
        .filter(ContentStructureSummary.channel_id == channel_id, ContentStructureSummary.video_id.in_(ids))
        .all()
    }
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
        run = runs.get(video.id)
        if not is_structured(db, run, model=model):
            continue
        summary = summaries.get(video.id)
        if summary is None:
            continue
        perf = perfs.get(video.id)
        key = cohort_key_for_bucket(perf.performance_bucket if perf else None)
        if key is None:
            continue
        formula = classify_title(video.title)
        archetype = summary.archetype
        alignment = alignment_for(formula, archetype)
        feats = analyze_title(video.title)
        buckets[key].append(
            {
                "id": video.id,
                "title": video.title,
                "relative_performance": float(perf.relative_performance)
                if perf and perf.relative_performance is not None
                else None,
                "performance_bucket": perf.performance_bucket if perf else None,
                "formula": formula,
                "alignment": alignment,
                "archetype": archetype,
                "title_word_count": feats.title_word_count,
                "has_question": feats.title_contains_question,
            }
        )

    return {
        "channel_id": channel_id,
        "formula_version": FORMULA_VERSION,
        "cohorts": {k: summarize_titles_cohort(buckets[k]) for k in COHORT_KEYS},
    }
