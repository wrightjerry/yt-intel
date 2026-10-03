"""Beat sheet + chapter plan pass."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import PROMPT_SCRIPT_BEATS
from app.production.openai_client import parse_json_object
from app.production.script_passes.helpers import sum_beat_seconds


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def run_beat_sheet(
    *,
    client: Completer,
    settings: Settings,
    architect: dict[str, Any],
    claims: list[dict[str, Any]],
    project_title: str,
) -> dict[str, Any]:
    minutes = float(architect.get("recommended_duration_minutes") or settings.script_default_target_minutes)
    budget_seconds = int(round(minutes * 60))
    wpm = settings.narrator_wpm
    target_wc = int(round(minutes * wpm))

    system = (
        "You build a documentary BEAT SHEET before prose is written. Return JSON: "
        "{\"beats\":[...], \"chapters\":[{\"id\",\"title\",\"purpose\"}], "
        "\"total_estimated_seconds\": number}. "
        "Each beat: beat_id, chapter_id, chapter_title, purpose, estimated_seconds, "
        "viewer_question, information_delivered, claim_ids (from provided claims only), "
        "story_function (HOOK|SETUP|QUESTION|EVIDENCE|EXPLANATION|HUMAN_STORY|"
        "COMPLICATION|CONTRADICTION|REVEAL|CONSEQUENCE|TRANSITION|PAYOFF). "
        "Aim for roughly 35-55 beats for long-form, but do not force the count — "
        "each beat must earn its place. "
        f"Total estimated_seconds across beats should be approximately {budget_seconds} "
        f"(~{minutes} minutes / ~{target_wc} words at {wpm} WPM). "
        "Do NOT write full narration yet — only beat purposes and timing. "
        "Never invent claim_ids."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_BEATS,
            "title": project_title,
            "story_architecture": {
                k: v for k, v in architect.items() if not str(k).startswith("_")
            },
            "script_usable_claims": claims,
            "budget_seconds": budget_seconds,
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    beats = data.get("beats") or []
    if not isinstance(beats, list) or len(beats) < 8:
        raise RuntimeError("Beat sheet returned too few beats")

    # Normalize beat ids / estimated seconds
    normalized: list[dict[str, Any]] = []
    for i, raw in enumerate(beats):
        if not isinstance(raw, dict):
            continue
        try:
            secs = int(float(raw.get("estimated_seconds") or raw.get("approx_seconds") or 20))
        except (TypeError, ValueError):
            secs = 20
        secs = max(5, min(180, secs))
        claim_ids = []
        usable = {str(c["id"]) for c in claims}
        for cid in raw.get("claim_ids") or []:
            sid = str(cid).strip()
            if sid in usable and sid not in claim_ids:
                claim_ids.append(sid)
        normalized.append(
            {
                "beat_id": str(raw.get("beat_id") or raw.get("id") or f"b{i + 1}"),
                "chapter_id": str(raw.get("chapter_id") or "ch1")[:64],
                "chapter_title": (raw.get("chapter_title") or "")[:200] or None,
                "purpose": (raw.get("purpose") or raw.get("information_delivered") or "")[:500],
                "estimated_seconds": secs,
                "viewer_question": (raw.get("viewer_question") or "")[:300] or None,
                "information_delivered": (raw.get("information_delivered") or "")[:500] or None,
                "claim_ids": claim_ids,
                "story_function": str(raw.get("story_function") or "SETUP").upper(),
            }
        )

    total = sum_beat_seconds(normalized)
    # Soft rescale if way off budget (>25% miss)
    if total > 0 and abs(total - budget_seconds) / budget_seconds > 0.25:
        scale = budget_seconds / total
        for b in normalized:
            b["estimated_seconds"] = max(5, min(180, int(round(b["estimated_seconds"] * scale))))
        total = sum_beat_seconds(normalized)

    chapters = data.get("chapters") or architect.get("chapter_outline") or []
    return {
        "beats": normalized,
        "chapters": chapters if isinstance(chapters, list) else [],
        "total_estimated_seconds": total,
        "budget_seconds": budget_seconds,
        "_usage": usage,
        "_prompt_version": PROMPT_SCRIPT_BEATS,
    }
