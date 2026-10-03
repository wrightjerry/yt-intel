"""Story Architect pass — skeleton only, no prose."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import PROMPT_SCRIPT_ARCHITECT
from app.production.openai_client import parse_json_object


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def run_architect(
    *,
    client: Completer,
    settings: Settings,
    project_title: str,
    original_angle: str | None,
    creative_brief: dict | None,
    story_architecture_8a: dict | None,
    competitor_analysis: dict | None,
    claims: list[dict[str, Any]],
) -> dict[str, Any]:
    target = settings.script_default_target_minutes
    dmin = settings.script_duration_min_minutes
    dmax = settings.script_duration_max_minutes
    wpm = settings.narrator_wpm
    target_words = int(round(target * wpm))

    system = (
        "You are the Story Architect for an animated business documentary. "
        "Do NOT write narration prose. Return JSON only with keys: "
        "central_question, viewer_promise, core_thesis, initial_assumption, "
        "central_contradiction, why_it_matters, financial_stakes, human_stakes, "
        "key_reveal_1, key_reveal_2, key_reveal_3, additional_reveals (array), "
        "economic_mechanism, human_story, counterargument_or_complication, ending_payoff, "
        "recommended_duration_minutes (number), duration_rationale (string), "
        "chapter_outline (array of {id, title, purpose}). "
        f"Allowed spoken runtime is {dmin}-{dmax} minutes (hard floor {dmin}; never shorter). "
        f"Default target ~{target} min (~{target_words} words at {wpm} WPM). "
        "Choose recommended_duration_minutes from story depth and claim support — "
        "prefer ~12-16 for focused topics, ~15-18 when there are multiple turns/reveals, "
        f"and only approach {dmax} when the ledger clearly supports that depth. "
        "Never pad with repetition or invented scenes to hit a number. "
        "Consume Phase 8A story architecture as input context; refine for script writing. "
        "Only use facts supportable by the provided claims."
    )
    if settings.product_voice_notes.strip():
        system += f" Product voice notes: {settings.product_voice_notes.strip()[:1500]}"

    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_ARCHITECT,
            "title": project_title,
            "original_angle": original_angle,
            "brief": creative_brief,
            "story_architecture_8a": story_architecture_8a,
            "competitor_analysis": competitor_analysis,
            "script_usable_claims": claims,
            "duration_range_minutes": {"min": dmin, "default": target, "max": dmax},
            "narrator_wpm": wpm,
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    # Clamp recommended duration into allowed band
    try:
        rec = float(data.get("recommended_duration_minutes") or target)
    except (TypeError, ValueError):
        rec = float(target)
    rec = max(float(dmin), min(float(dmax), rec))
    data["recommended_duration_minutes"] = rec
    data["_usage"] = usage
    data["_prompt_version"] = PROMPT_SCRIPT_ARCHITECT
    return data
