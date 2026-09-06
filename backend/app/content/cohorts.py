from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.config import get_settings
from app.content.analysis import NORMAL_BUCKETS, OUTLIER_BUCKETS, UNDER_BUCKETS
from app.content.pipeline import framework_model, is_structured, list_eligible_videos
from app.content.structure import STRUCTURE_PROMPT_VERSION
from app.models import ContentAnalysisRun, ContentStructureSection, ContentStructureSummary, VideoPerformanceMetric

CohortKey = Literal["breakout", "normal", "under"]
COHORT_KEYS: tuple[CohortKey, ...] = ("breakout", "normal", "under")


def cohort_key_for_bucket(bucket: str | None) -> CohortKey | None:
    if not bucket:
        return None
    if bucket in OUTLIER_BUCKETS:
        return "breakout"
    if bucket in NORMAL_BUCKETS:
        return "normal"
    if bucket in UNDER_BUCKETS:
        return "under"
    return None


def median(values: list[float]) -> float | None:
    if not values:
        return None
    xs = sorted(values)
    n = len(xs)
    mid = n // 2
    if n % 2:
        return float(xs[mid])
    return float(xs[mid - 1] + xs[mid]) / 2.0


def mode_with_share(values: list[str]) -> tuple[str | None, float | None]:
    if not values:
        return None, None
    counts = Counter(values)
    label, n = counts.most_common(1)[0]
    return label, n / len(values)


def summarize_cohort(rows: list[dict[str, Any]]) -> dict[str, Any]:
    hooks = [float(r["hook_seconds"]) for r in rows if r.get("hook_seconds") is not None]
    stakes = [float(r["first_stake_start"]) for r in rows if r.get("first_stake_start") is not None]
    archetypes = [str(r["archetype"]) for r in rows if r.get("archetype")]
    devices: list[str] = []
    for r in rows:
        for d in r.get("hook_devices") or []:
            devices.append(str(d))
    top_a, share_a = mode_with_share(archetypes)
    top_d, _ = mode_with_share(devices)
    share_d: float | None = None
    videos_with_dev = [r for r in rows if r.get("hook_devices")]
    if videos_with_dev and top_d:
        hit = sum(1 for r in videos_with_dev if top_d in (r.get("hook_devices") or []))
        share_d = hit / len(videos_with_dev)
    return {
        "n": len(rows),
        "median_hook_seconds": median(hooks),
        "top_archetype": top_a,
        "top_archetype_share": share_a,
        "top_hook_device": top_d,
        "top_hook_device_share": share_d,
        "median_first_stake_start": median(stakes),
        "videos": list(rows),
    }


def build_cohorts_board(db: Session, channel_id: str) -> dict[str, Any]:
    settings = get_settings()
    model = framework_model(settings)
    eligible = list_eligible_videos(db, channel_id)
    if not eligible:
        empty = {k: summarize_cohort([]) for k in COHORT_KEYS}
        return {
            "channel_id": channel_id,
            "prompt_version": STRUCTURE_PROMPT_VERSION,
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
    structured_runs = []
    for v in eligible:
        run = runs.get(v.id)
        if not is_structured(db, run, model=model):
            continue
        summary = summaries.get(v.id)
        if summary is None:
            continue
        structured_runs.append((v, run, summary))

    run_ids = [r.id for _, r, _ in structured_runs]
    sections_by_run: dict[str, list[ContentStructureSection]] = defaultdict(list)
    if run_ids:
        for sec in db.query(ContentStructureSection).filter(ContentStructureSection.run_id.in_(run_ids)).all():
            sections_by_run[sec.run_id].append(sec)

    buckets: dict[CohortKey, list[dict[str, Any]]] = {k: [] for k in COHORT_KEYS}
    for video, run, summary in structured_runs:
        assert run is not None
        perf = perfs.get(video.id)
        key = cohort_key_for_bucket(perf.performance_bucket if perf else None)
        if key is None:
            continue
        hook = next((s for s in sections_by_run.get(run.id, []) if s.role == "hook"), None)
        hook_seconds = None
        devices: list[str] = []
        if hook is not None:
            hook_seconds = float(hook.end_seconds) - float(hook.start_seconds)
            try:
                raw = json.loads(hook.devices_json or "[]")
                if isinstance(raw, list):
                    devices = [str(d) for d in raw]
            except json.JSONDecodeError:
                devices = []
        buckets[key].append(
            {
                "id": video.id,
                "title": video.title,
                "relative_performance": float(perf.relative_performance)
                if perf and perf.relative_performance is not None
                else None,
                "performance_bucket": perf.performance_bucket if perf else None,
                "hook_seconds": hook_seconds,
                "archetype": summary.archetype,
                "hook_devices": devices,
                "first_stake_start": float(summary.first_stake_start)
                if summary.first_stake_start is not None
                else None,
            }
        )

    return {
        "channel_id": channel_id,
        "prompt_version": STRUCTURE_PROMPT_VERSION,
        "cohorts": {k: summarize_cohort(buckets[k]) for k in COHORT_KEYS},
    }
