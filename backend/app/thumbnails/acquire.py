from __future__ import annotations

import hashlib
from io import BytesIO

from PIL import Image

from app.content.analysis import (
    ACTIVE_JOB,
    CLEARED_JOB,
    ENQUEUE_MAX,
    SETTLED_JOB,
    pick_cohort15,
)

JOB_TYPE = "fetch_thumbnail"
SOURCE = "youtube_cdn"

# Keep short — ConnectTimeout × many URLs made Acquire look "stuck for minutes".
_CDN_SUFFIXES = (
    "hqdefault.jpg",
    "mqdefault.jpg",
)

__all__ = [
    "ACTIVE_JOB",
    "CLEARED_JOB",
    "ENQUEUE_MAX",
    "JOB_TYPE",
    "SETTLED_JOB",
    "SOURCE",
    "cdn_fallback_urls",
    "image_hash",
    "parse_image_meta",
    "pick_cohort15",
]


def image_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cdn_fallback_urls(youtube_video_id: str, primary_url: str | None) -> list[str]:
    """At most 3 URLs (primary + 2 fallbacks)."""
    yid = (youtube_video_id or "").strip()
    out: list[str] = []
    seen: set[str] = set()

    def add(u: str | None) -> None:
        if not u:
            return
        u = u.strip()
        if not u or u in seen:
            return
        seen.add(u)
        out.append(u)

    add(primary_url)
    if yid:
        for suf in _CDN_SUFFIXES:
            add(f"https://i.ytimg.com/vi/{yid}/{suf}")
    return out[:3]


def parse_image_meta(data: bytes) -> tuple[int, int, str]:
    if not data:
        raise ValueError("empty image")
    img = Image.open(BytesIO(data))
    w, h = img.size
    fmt = (img.format or "jpeg").lower()
    if fmt == "jpg":
        fmt = "jpeg"
    return int(w), int(h), fmt
