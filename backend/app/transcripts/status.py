from __future__ import annotations

ACTIVE_JOB = ("pending", "running", "retrying")
GOOD_QUALITY = {"excellent", "good", "usable"}
QUALITY_BUCKETS = (
    "missing",
    "pending",
    "excellent",
    "good",
    "usable",
    "poor",
    "failed",
    "unavailable",
)


def transcript_bucket(*, status: str | None, quality: str | None, job_open: bool = False) -> str:
    """Map a stored transcript row (or its absence) to a named quality bucket."""
    if job_open:
        return "pending"
    if status is None and quality is None:
        return "missing"
    if status in ACTIVE_JOB:
        return "pending"
    if status == "unavailable" or quality == "unavailable":
        return "unavailable"
    if status == "failed" or quality == "failed":
        return "failed"
    if quality == "poor":
        return "poor"
    if quality in GOOD_QUALITY:
        return quality
    return "pending"


def matches_transcript_filter(bucket: str, quality_filter: str | None) -> bool:
    if not quality_filter:
        return True
    if quality_filter == "complete":
        return bucket in GOOD_QUALITY
    return bucket == quality_filter
