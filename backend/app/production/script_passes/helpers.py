"""Shared helpers for Phase 8B script passes."""

from __future__ import annotations

from typing import Any

from app.production.constants import STORY_FUNCTION_TO_BEAT_ROLE


def map_story_function_to_role(story_function: str | None) -> str:
    key = (story_function or "setup").strip().lower()
    return STORY_FUNCTION_TO_BEAT_ROLE.get(key, "setup")


def claim_lookup(claims: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(c["id"]): c for c in claims if c.get("id")}


def filter_claims_for_ids(
    claims: list[dict[str, Any]], claim_ids: list[str] | None
) -> list[dict[str, Any]]:
    if not claim_ids:
        return []
    by_id = claim_lookup(claims)
    out: list[dict[str, Any]] = []
    for cid in claim_ids:
        c = by_id.get(str(cid))
        if c and c not in out:
            out.append(c)
    return out


def narration_word_count(beats: list[dict[str, Any]]) -> int:
    import re

    text = " ".join(b.get("narration") or "" for b in beats)
    return len(re.findall(r"\b\w+\b", text))


def sum_beat_seconds(beats: list[dict[str, Any]]) -> int:
    return sum(int(b.get("approx_seconds") or b.get("estimated_seconds") or 0) for b in beats)


def group_beats_by_chapter(beats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group beats into chapter blobs for chapter-wise critic."""
    chapters: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for b in beats:
        cid = b.get("chapter_id") or "_default"
        title = b.get("chapter_title") or "Chapter"
        if current is None or current["chapter_id"] != cid:
            current = {"chapter_id": cid, "chapter_title": title, "beats": []}
            chapters.append(current)
        current["beats"].append(b)
    return chapters
