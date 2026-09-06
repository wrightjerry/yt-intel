from __future__ import annotations

import hashlib
from typing import Any, Sequence

ANALYSIS_VERSION = "content_v1"
PROMPT_VERSION = "spine_v1"
MODEL = ""  # no LLM in 4A
ELIGIBLE_QUALITY = frozenset({"excellent", "good", "usable"})
CHUNK_TARGET_CHARS = 8000  # ~2k tokens rough
CHUNK_MAX_CHARS = 10000
ENQUEUE_MAX = 30
ACTIVE_JOB = frozenset({"pending", "running", "retrying"})
SETTLED_JOB = frozenset({"completed", "failed"})
CLEARED_JOB = "cleared"
JOB_TYPE = "analyze_content"

OUTLIER_BUCKETS = frozenset({"major_outlier", "breakout", "strong"})
NORMAL_BUCKETS = frozenset({"normal"})
UNDER_BUCKETS = frozenset({"underperformer", "severe_underperformer"})


def source_hash(
    *,
    full_text: str | None,
    analysis_version: str = ANALYSIS_VERSION,
    prompt_version: str = PROMPT_VERSION,
    model: str = MODEL,
) -> str:
    body = (full_text or "").strip()
    payload = f"{analysis_version}\n{prompt_version}\n{model}\n{body}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def chunk_segments(
    segments: Sequence[Any],
    *,
    target_chars: int = CHUNK_TARGET_CHARS,
    max_chars: int = CHUNK_MAX_CHARS,
) -> list[dict[str, Any]]:
    """Group timestamped segments into sequential chunks for later LLM extract."""
    ordered = sorted(
        segments,
        key=lambda s: (float(getattr(s, "start_seconds", 0) or 0), int(getattr(s, "segment_index", 0) or 0)),
    )
    chunks: list[dict[str, Any]] = []
    buf: list[Any] = []
    buf_chars = 0

    def flush() -> None:
        nonlocal buf, buf_chars
        if not buf:
            return
        text = " ".join((getattr(s, "text", None) or "").strip() for s in buf if (getattr(s, "text", None) or "").strip())
        start = float(getattr(buf[0], "start_seconds", 0) or 0)
        end = float(getattr(buf[-1], "end_seconds", start) or start)
        chunks.append(
            {
                "chunk_index": len(chunks),
                "start_seconds": start,
                "end_seconds": end,
                "text": text,
                "text_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "token_estimate": estimate_tokens(text),
            }
        )
        buf = []
        buf_chars = 0

    for seg in ordered:
        text = (getattr(seg, "text", None) or "").strip()
        if not text:
            continue
        extra = len(text) + (1 if buf else 0)
        if buf and buf_chars + extra > max_chars:
            flush()
        buf.append(seg)
        buf_chars += extra
        if buf_chars >= target_chars:
            flush()
    flush()
    return chunks


def is_eligible_transcript(quality_status: str | None) -> bool:
    return (quality_status or "") in ELIGIBLE_QUALITY


def pick_cohort15(
    rows: Sequence[dict[str, Any]],
    *,
    per_bucket: int = 5,
) -> list[str]:
    """Pick up to 5 outlier + 5 normal + 5 under by relative_performance among eligible rows.

    Each row: {id, performance_bucket, relative_performance}
    """
    def take(buckets: frozenset[str], reverse: bool) -> list[str]:
        pool = [r for r in rows if (r.get("performance_bucket") or "") in buckets]
        pool.sort(key=lambda r: (r.get("relative_performance") is not None, r.get("relative_performance") or 0), reverse=reverse)
        return [str(r["id"]) for r in pool[:per_bucket]]

    ids: list[str] = []
    seen: set[str] = set()
    for vid in take(OUTLIER_BUCKETS, reverse=True) + take(NORMAL_BUCKETS, reverse=True) + take(UNDER_BUCKETS, reverse=False):
        if vid in seen:
            continue
        seen.add(vid)
        ids.append(vid)
    return ids
