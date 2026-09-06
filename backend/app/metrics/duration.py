from __future__ import annotations

import re

_ISO8601 = re.compile(
    r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?$"
)


def parse_iso8601_duration(value: str | None) -> int | None:
    """Parse YouTube ISO-8601 durations like PT1H2M10S into seconds."""
    if not value:
        return None
    match = _ISO8601.fullmatch(value.strip())
    if not match:
        return None
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    if hours == 0 and minutes == 0 and seconds == 0 and value.strip() == "PT":
        return 0
    if hours == minutes == seconds == 0 and value.strip() != "PT0S":
        # PT with no components that aren't zero-duration — reject empty PT
        if not any(match.group(g) for g in ("hours", "minutes", "seconds")):
            return None
    return hours * 3600 + minutes * 60 + seconds


def is_short(duration_seconds: int | None, *, shorts_max_seconds: int = 60) -> bool:
    if duration_seconds is None:
        return False
    return duration_seconds <= shorts_max_seconds
