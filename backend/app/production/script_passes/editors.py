"""Story editor + retention editor passes."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import PROMPT_SCRIPT_RETENTION_EDIT, PROMPT_SCRIPT_STORY_EDIT
from app.production.openai_client import parse_json_object
from app.production.script import normalize_beat


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def _apply_patched_beats(
    original: list[dict[str, Any]],
    patched: list[Any],
    usable_ids: set[str],
) -> list[dict[str, Any]]:
    if not patched:
        return original
    out: list[dict[str, Any]] = []
    for i, raw in enumerate(patched):
        if not isinstance(raw, dict):
            continue
        base = original[i] if i < len(original) else {}
        merged = {**base, **raw}
        nb = normalize_beat(merged, usable_claim_ids=usable_ids, index=i)
        if nb:
            out.append(nb)
    return out if len(out) >= max(3, len(original) // 2) else original


def run_story_edit(
    *,
    client: Completer,
    settings: Settings,
    architect: dict[str, Any],
    beats: list[dict[str, Any]],
    usable_claim_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    system = (
        "You are a Story Editor for a documentary script. Do NOT rewrite from scratch. "
        "Return JSON: {\"issues\":[{\"severity\",\"beat_ids\",\"note\"}], "
        "\"beats\":[...patched beats only if changes needed...]}. "
        "Find: repetition, weak chapters, slow setup, missing explanations, premature reveals, "
        "unearned conclusions, weak transitions, unresolved questions, redundant examples, "
        "generic AI language, places the viewer already understands. "
        "If a beat is fine, keep narration identical. Revise only what requires revision. "
        "Preserve claim_ids. Never invent facts."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_STORY_EDIT,
            "story_architecture": {
                k: v for k, v in architect.items() if not str(k).startswith("_")
            },
            "beats": beats,
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    issues = data.get("issues") if isinstance(data.get("issues"), list) else []
    new_beats = _apply_patched_beats(beats, data.get("beats") or [], usable_claim_ids)
    report = {"issues": issues, "issues_count": len(issues), "_usage": usage}
    return new_beats, report


def run_retention_edit(
    *,
    client: Completer,
    settings: Settings,
    beats: list[dict[str, Any]],
    usable_claim_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    system = (
        "You are a Retention Editor for an intelligent business documentary. "
        "Return JSON: {\"issues\":[{\"kind\",\"beat_ids\",\"note\"}], \"beats\":[...optional patches...]}. "
        "Every ~30-60 seconds there should be a meaningful reason to continue: "
        "new question, evidence, contradiction, human consequence, mechanism, reveal. "
        "Use intellectual retention (question→partial answer→complication→evidence→reveal). "
        "FORBIDDEN: 'what happened next will shock you', repeated 'here's the crazy part', "
        "MrBeast-style fake cliffhangers. "
        "Fix dead zones without manufacturing sensationalism. Preserve claim_ids."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_RETENTION_EDIT,
            "beats": beats,
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    issues = data.get("issues") if isinstance(data.get("issues"), list) else []
    new_beats = _apply_patched_beats(beats, data.get("beats") or [], usable_claim_ids)
    report = {"issues": issues, "issues_count": len(issues), "_usage": usage}
    return new_beats, report
