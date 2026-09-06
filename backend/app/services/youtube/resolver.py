from __future__ import annotations

from dataclasses import dataclass
import re

CHANNEL_ID_RE = re.compile(r"^UC[\w-]{22}$")
HANDLE_RE = re.compile(r"^@[A-Za-z0-9._-]{1,30}$")

_REJECT_URL = (
    "Use @handle or a UC… channel ID, not a URL. "
    "Example: @coldfusion or UCxxxxxxxxxxxxxxxxxxxxxx"
)


@dataclass(frozen=True)
class ChannelRef:
    kind: str  # id | handle
    value: str


def parse_channel_input(raw: str) -> ChannelRef:
    text = (raw or "").strip()
    if not text:
        raise ValueError("Channel input is empty")

    if "://" in text or "youtube.com" in text.lower() or "youtu.be" in text.lower() or "/" in text:
        raise ValueError(_REJECT_URL)

    if CHANNEL_ID_RE.match(text):
        return ChannelRef("id", text)

    if HANDLE_RE.match(text):
        return ChannelRef("handle", text[1:])

    raise ValueError(_REJECT_URL)
