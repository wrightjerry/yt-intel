from __future__ import annotations


def classify_content_format(
    *,
    duration_seconds: int | None,
    live_broadcast_content: str | None = None,
    is_short: bool | None = None,
    shorts_max_seconds: int = 60,
) -> str:
    live = (live_broadcast_content or "").strip().lower()
    if live == "live":
        return "live"
    if live == "upcoming":
        return "premiere"
    if is_short or (duration_seconds is not None and duration_seconds <= shorts_max_seconds):
        return "short"
    if duration_seconds is None:
        return "unknown"
    return "long_form"
