from __future__ import annotations

from app.logging import get_logger
from app.services.youtube.client import YouTubeClient
from app.services.youtube.resolver import ChannelRef, parse_channel_input

log = get_logger("youtube.resolve")

CHANNEL_PARTS = "snippet,statistics,contentDetails"


class ChannelNotFound(Exception):
    pass


def fetch_channel_by_ref(client: YouTubeClient, ref: ChannelRef) -> dict:
    params: dict[str, str] = {"part": CHANNEL_PARTS, "maxResults": "1"}
    if ref.kind == "id":
        params["id"] = ref.value
    elif ref.kind == "handle":
        params["forHandle"] = ref.value
    else:
        raise ChannelNotFound(f"Unsupported channel ref kind: {ref.kind}")

    data = client.channels_list(**params)
    items = data.get("items") or []
    if not items:
        raise ChannelNotFound(f"YouTube returned no channel for {ref.kind}={ref.value}")
    return items[0]


def resolve_channel(client: YouTubeClient, raw_input: str) -> dict:
    ref = parse_channel_input(raw_input)
    return fetch_channel_by_ref(client, ref)
