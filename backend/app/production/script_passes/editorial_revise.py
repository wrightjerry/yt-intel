"""Topic-agnostic surgical editorial revise pass for Phase 8B."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import (
    EDITORIAL_NOTES_MAX_CHARS,
    PROMPT_SCRIPT_EDITORIAL_REVISE,
)
from app.production.openai_client import parse_json_object


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def run_editorial_revise(
    *,
    client: Completer,
    settings: Settings,
    project_title: str,
    revision_notes: str,
    beats: list[dict[str, Any]],
    claims: list[dict[str, Any]],
    creative_brief: dict | None = None,
    titles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Apply user editorial notes surgically to an existing script.

    Topic-agnostic: works for any documentary subject. Does not invent facts
    beyond provided claims. Returns revised beats + change_log + reports.
    """
    notes = (revision_notes or "").strip()[:EDITORIAL_NOTES_MAX_CHARS]
    if len(notes) < 8:
        raise ValueError("Revision notes are too short — describe what to fix")

    claim_ids = [str(c.get("id")) for c in claims if c.get("id")]
    system = (
        "You are a surgical editorial reviser for an animated business/economics documentary "
        "script (spoken narration beats). Topic varies by project — follow the provided claims "
        "and notes; do not assume any specific industry.\n\n"
        "HARD RULES:\n"
        "- Apply ONLY what the revision_notes ask for. Preserve accurate, useful, on-brand material.\n"
        "- Do NOT regenerate the whole documentary from scratch.\n"
        "- Do NOT invent facts, statistics, laws, company actions, or quotes not supported by "
        "provided claims. If notes ask for a fact not in claims, either omit it or mark it "
        "clearly as ILLUSTRATION / HYPOTHETICAL and do not attach claim_ids.\n"
        "- claim_ids on a beat may only use IDs from the provided claims list.\n"
        "- Named people: every named human must set story_type to REAL, COMPOSITE, or HYPOTHETICAL. "
        "REAL requires claim support. COMPOSITE/HYPOTHETICAL must be disclosed in narration "
        "(\"Imagine…\", \"a composite borrower…\"). Never use fake quotations for composites.\n"
        "- Prefer one illustrative borrower over many invented characters when notes ask to simplify.\n"
        "- Do not pad for runtime. You may delete, merge, or add beats when notes require it.\n"
        "- Prefer economic mechanism and evidence over generic motivational hardship language "
        "when notes ask for that rebalance.\n"
        "- Avoid unsupported intent language (\"designed to trap\") unless a claim supports intent; "
        "prefer incentives, effects, documented outcomes.\n"
        "- Keep narration speakable and calm/investigative.\n"
        "- beats array: PREFER returning the FULL revised script (all beats, same ids). "
        "If notes only touch a few beats, you MAY return ONLY those changed beats (same ids) — "
        "the system will merge them into the original. Never return an empty beats array.\n\n"
        "Return JSON only with keys:\n"
        "beats: array of {id, chapter_id, chapter_title, narration, approx_seconds, claim_ids, "
        "beat_role, story_type?}\n"
        "change_log: array of {beat_id, action, old_summary, new_summary, reason}\n"
        "removed_beat_ids: array of strings\n"
        "human_story_report: array of {name, story_type, disclosure_or_source_note}\n"
        "notes_applied_summary: short string\n"
        "unresolved_requests: array of strings (notes you could not fulfill without inventing facts)\n"
    )
    if settings.product_voice_notes.strip():
        system += f"\nProduct voice notes: {settings.product_voice_notes.strip()[:1500]}"

    # Compact beat payload for the model
    beat_payload = []
    for b in beats:
        beat_payload.append(
            {
                "id": b.get("id"),
                "chapter_id": b.get("chapter_id"),
                "chapter_title": b.get("chapter_title"),
                "narration": b.get("narration"),
                "approx_seconds": b.get("approx_seconds") or b.get("estimated_seconds"),
                "claim_ids": b.get("claim_ids") or [],
                "beat_role": b.get("beat_role"),
            }
        )

    brief_slim = None
    if isinstance(creative_brief, dict):
        brief_slim = {
            k: creative_brief.get(k)
            for k in (
                "central_question",
                "core_thesis",
                "central_contradiction",
                "financial_stakes",
                "original_angle",
                "viewer_promise",
            )
            if creative_brief.get(k)
        }

    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_EDITORIAL_REVISE,
            "project_title": project_title,
            "revision_notes": notes,
            "script_usable_claims": claims,
            "allowed_claim_ids": claim_ids,
            "creative_brief_excerpt": brief_slim,
            "current_beats": beat_payload,
            "current_titles": (titles or [])[:8],
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    data["_usage"] = usage
    data["_prompt_version"] = PROMPT_SCRIPT_EDITORIAL_REVISE
    data["_notes_chars"] = len(notes)
    return data
