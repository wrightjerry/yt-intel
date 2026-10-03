"""Chapter-by-chapter narration writing + packaging assembly."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import (
    MIN_THUMB_CONCEPTS,
    MIN_TITLE_OPTIONS,
    PROMPT_SCRIPT_CHAPTER,
    PROMPT_SCRIPT_TITLES,
)
from app.production.openai_client import parse_json_object
from app.production.script import normalize_beat, normalize_thumbs, normalize_titles
from app.production.script_passes.helpers import filter_claims_for_ids, map_story_function_to_role


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def _chapter_groups(beat_sheet: dict[str, Any]) -> list[dict[str, Any]]:
    beats = beat_sheet.get("beats") or []
    order: list[str] = []
    groups: dict[str, dict[str, Any]] = {}
    for b in beats:
        cid = str(b.get("chapter_id") or "ch1")
        if cid not in groups:
            order.append(cid)
            groups[cid] = {
                "chapter_id": cid,
                "chapter_title": b.get("chapter_title") or cid,
                "beats": [],
            }
        groups[cid]["beats"].append(b)
    # Prefer explicit chapters list for titles
    for ch in beat_sheet.get("chapters") or []:
        if not isinstance(ch, dict):
            continue
        cid = str(ch.get("id") or ch.get("chapter_id") or "")
        if cid in groups:
            if ch.get("title"):
                groups[cid]["chapter_title"] = ch["title"]
            if ch.get("purpose"):
                groups[cid]["purpose"] = ch["purpose"]
    return [groups[cid] for cid in order]


def write_chapter(
    *,
    client: Completer,
    settings: Settings,
    architect: dict[str, Any],
    beat_sheet: dict[str, Any],
    chapter: dict[str, Any],
    next_chapter: dict[str, Any] | None,
    previous_ending: str | None,
    all_claims: list[dict[str, Any]],
    project_title: str,
    unresolved_questions: list[str],
) -> list[dict[str, Any]]:
    chapter_claim_ids: list[str] = []
    for b in chapter.get("beats") or []:
        for cid in b.get("claim_ids") or []:
            if cid not in chapter_claim_ids:
                chapter_claim_ids.append(cid)
    relevant_claims = filter_claims_for_ids(all_claims, chapter_claim_ids)
    # Always include a small global claim pool so the writer isn't starved
    if len(relevant_claims) < 3:
        relevant_claims = all_claims[:12]

    system = (
        "You write ONE chapter of spoken documentary narration for Victoria (ElevenLabs). "
        "Return JSON: {\"beats\":[{\"id\",\"narration\",\"approx_seconds\",\"claim_ids\","
        "\"beat_role\",\"chapter_id\",\"chapter_title\",\"story_function\"}]}. "
        "Write for spoken delivery: clear, conversational, intelligent, curious. "
        "Use contractions. Vary sentence length. No 'welcome back', no TikTok hype, "
        "no 'what happened next will shock you'. "
        "HARD RULE: factual assertions must cite claim_ids from provided claims only. "
        "supported_inference claims must be framed as inference, not proven fact. "
        "Do not invent evidence or factual bridges. "
        "Expand through mechanism, human consequence, and revelation — never pad by repetition. "
        "Respect each beat's purpose and estimated_seconds as a time budget."
    )
    if settings.product_voice_notes.strip():
        system += f" Voice notes: {settings.product_voice_notes.strip()[:1000]}"

    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_CHAPTER,
            "title": project_title,
            "story_architecture": {
                k: v for k, v in architect.items() if not str(k).startswith("_")
            },
            "full_beat_sheet_summary": [
                {
                    "beat_id": b.get("beat_id"),
                    "chapter_id": b.get("chapter_id"),
                    "story_function": b.get("story_function"),
                    "purpose": b.get("purpose"),
                }
                for b in (beat_sheet.get("beats") or [])
            ],
            "current_chapter": chapter,
            "next_chapter_purpose": (next_chapter or {}).get("purpose")
            or (next_chapter or {}).get("chapter_title"),
            "previous_chapter_ending": previous_ending,
            "unresolved_viewer_questions": unresolved_questions,
            "allowed_claims": relevant_claims,
        },
        ensure_ascii=False,
    )
    text, _usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    usable_ids = {str(c["id"]) for c in all_claims}
    out: list[dict[str, Any]] = []
    raw_beats = data.get("beats") or []

    # Prefer aligning to sheet order if counts match-ish; else use model order
    sheet_beats = chapter.get("beats") or []
    for i, raw in enumerate(raw_beats):
        if not isinstance(raw, dict):
            continue
        sheet = sheet_beats[i] if i < len(sheet_beats) else {}
        role = raw.get("beat_role") or map_story_function_to_role(
            raw.get("story_function") or sheet.get("story_function")
        )
        merged = {
            "id": raw.get("id") or sheet.get("beat_id") or f"{chapter['chapter_id']}_{i + 1}",
            "chapter_id": chapter.get("chapter_id"),
            "chapter_title": chapter.get("chapter_title"),
            "narration": raw.get("narration") or raw.get("text") or "",
            "approx_seconds": raw.get("approx_seconds")
            or sheet.get("estimated_seconds")
            or 20,
            "claim_ids": raw.get("claim_ids") or sheet.get("claim_ids") or [],
            "beat_role": role,
        }
        nb = normalize_beat(merged, usable_claim_ids=usable_ids, index=i)
        if nb:
            out.append(nb)
    if not out:
        raise RuntimeError(f"Chapter {chapter.get('chapter_id')} produced no beats")
    return out


def write_all_chapters(
    *,
    client: Completer,
    settings: Settings,
    architect: dict[str, Any],
    beat_sheet: dict[str, Any],
    all_claims: list[dict[str, Any]],
    project_title: str,
    on_chapter: Any = None,
) -> list[dict[str, Any]]:
    groups = _chapter_groups(beat_sheet)
    if not groups:
        raise RuntimeError("No chapters in beat sheet")

    all_beats: list[dict[str, Any]] = []
    previous_ending: str | None = None
    unresolved: list[str] = []
    for qi in (
        architect.get("central_question"),
        architect.get("key_reveal_1"),
        architect.get("key_reveal_2"),
    ):
        if qi:
            unresolved.append(str(qi)[:200])

    for idx, chapter in enumerate(groups):
        next_ch = groups[idx + 1] if idx + 1 < len(groups) else None
        if on_chapter:
            on_chapter(idx + 1, len(groups), chapter.get("chapter_id"))
        chapter_beats = write_chapter(
            client=client,
            settings=settings,
            architect=architect,
            beat_sheet=beat_sheet,
            chapter=chapter,
            next_chapter=next_ch,
            previous_ending=previous_ending,
            all_claims=all_claims,
            project_title=project_title,
            unresolved_questions=unresolved,
        )
        all_beats.extend(chapter_beats)
        if chapter_beats:
            previous_ending = (chapter_beats[-1].get("narration") or "")[-400:]
            # Drop answered central questions heuristically as chapters progress
            if unresolved and idx > 0:
                unresolved = unresolved[1:]
    return all_beats


def write_titles_thumbs(
    *,
    client: Completer,
    settings: Settings,
    architect: dict[str, Any],
    project_title: str,
    beats: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sample = " ".join((b.get("narration") or "")[:120] for b in beats[:6])
    system = (
        "Return JSON {\"title_options\":[{\"title\",\"rationale\"}], "
        "\"thumbnail_concepts\":[{\"concept\",\"text_overlay\",\"mood\"}]}. "
        f"Provide at least {MIN_TITLE_OPTIONS} titles and {MIN_THUMB_CONCEPTS} thumbnail concepts. "
        "Titles for a serious business documentary — specific, curiosity-driven, not clickbait spam."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_TITLES,
            "working_title": project_title,
            "central_question": architect.get("central_question"),
            "core_thesis": architect.get("core_thesis"),
            "sample_narration": sample[:1500],
        },
        ensure_ascii=False,
    )
    text, _ = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    titles = normalize_titles(data.get("title_options") or data.get("titles"))
    thumbs = normalize_thumbs(data.get("thumbnail_concepts") or data.get("thumbnails"))
    if len(titles) < MIN_TITLE_OPTIONS:
        raise RuntimeError(f"Need at least {MIN_TITLE_OPTIONS} title options")
    if len(thumbs) < MIN_THUMB_CONCEPTS:
        raise RuntimeError(f"Need at least {MIN_THUMB_CONCEPTS} thumbnail concepts")
    return titles, thumbs
