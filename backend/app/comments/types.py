from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class NormalizedComment:
    youtube_comment_id: str
    video_youtube_id: str
    parent_youtube_id: str | None
    author_display_name: str | None
    author_channel_id: str | None
    text_raw: str
    like_count: int
    published_at: datetime | None
    updated_at: datetime | None
    reply_count: int
    is_reply: bool
    source: str = "youtube.data_api.v3"
    raw_payload: dict = field(default_factory=dict)
