from __future__ import annotations

import json
import re
from typing import Any

STRUCTURE_PROMPT_VERSION = "framework_extractor_v1"
FALLBACK_ARCHETYPE = "playbook"

SECTION_ROLES = frozenset({"hook", "context", "body", "conflict", "reveal", "close", "other"})
HOOK_DEVICES = frozenset(
    {
        "contradiction",
        "question",
        "pattern_interrupt",
        "financial_stakes",
        "personal_story",
        "countdown",
        "bold_claim",
        "pov_scenario",
    }
)
ARCHETYPES = frozenset(
    {
        "ladder",
        "hidden_mechanics",
        "myth_bust",
        "pov_regret",
        "case_breakdown",
        "playbook",
        "warning",
        "origin_story",
    }
)

_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def build_extract_prompt(
    chunks: list[dict[str, Any]],
    *,
    duration_seconds: float | int | None,
) -> tuple[str, str]:
    """Return (system, user) prompts for one-shot structure extract."""
    system = (
        "You reverse-engineer YouTube finance/business video structure. "
        "Reply with a single JSON object only (no markdown). "
        "Use only the closed menus provided. Evidence quotes must be short verbatim transcript spans."
    )
    payload = {
        "duration_seconds": duration_seconds,
        "section_roles": sorted(SECTION_ROLES),
        "hook_devices": sorted(HOOK_DEVICES),
        "archetypes": sorted(ARCHETYPES),
        "chunks": [
            {
                "index": int(c.get("index", i)),
                "start_seconds": float(c.get("start_seconds") or 0),
                "end_seconds": float(c.get("end_seconds") or 0),
                "text": c.get("text") or "",
            }
            for i, c in enumerate(chunks)
        ],
        "schema": {
            "archetype": "one of archetypes",
            "archetype_rationale": "short string",
            "sections": [
                {
                    "role": "one of section_roles",
                    "start_seconds": "number",
                    "end_seconds": "number",
                    "function_text": "one sentence",
                    "devices": "0-3 hook_devices (mainly on hook)",
                    "evidence_quote": "short quote",
                    "evidence_start": "number",
                    "evidence_end": "number",
                }
            ],
        },
    }
    user = (
        "Extract ordered sections covering the video timeline, plus one archetype.\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )
    return system, user


def parse_structure_response(text: str) -> dict[str, Any]:
    body = (text or "").strip()
    if not body:
        raise ValueError("empty model response")
    fence = _JSON_FENCE.search(body)
    if fence:
        body = fence.group(1).strip()
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        start = body.find("{")
        end = body.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("model response is not JSON") from None
        data = json.loads(body[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("structure JSON must be an object")
    return data


def derive_timing(sections: list[dict[str, Any]]) -> dict[str, float | None]:
    timing: dict[str, float | None] = {
        "first_stake_start": None,
        "first_stake_end": None,
        "conflict_peak_start": None,
        "conflict_peak_end": None,
        "reveal_start": None,
        "reveal_end": None,
    }
    for sec in sections:
        role = sec.get("role")
        if role == "hook" and timing["first_stake_start"] is None:
            timing["first_stake_start"] = float(sec["start_seconds"])
            timing["first_stake_end"] = float(sec["end_seconds"])
        elif role == "conflict" and timing["conflict_peak_start"] is None:
            timing["conflict_peak_start"] = float(sec["start_seconds"])
            timing["conflict_peak_end"] = float(sec["end_seconds"])
        elif role == "reveal" and timing["reveal_start"] is None:
            timing["reveal_start"] = float(sec["start_seconds"])
            timing["reveal_end"] = float(sec["end_seconds"])
    return timing


def normalize_structure(raw: dict[str, Any], *, duration_seconds: float | int | None) -> dict[str, Any]:
    duration = float(duration_seconds or 0)
    archetype_raw = str(raw.get("archetype") or "").strip()
    rationale = str(raw.get("archetype_rationale") or "").strip()
    if archetype_raw in ARCHETYPES:
        archetype = archetype_raw
    else:
        archetype = FALLBACK_ARCHETYPE
        label = archetype_raw or "unknown"
        rationale = f"[remapped from {label}] {rationale}".strip()

    sections_in = raw.get("sections") or []
    if not isinstance(sections_in, list):
        sections_in = []

    sections: list[dict[str, Any]] = []
    for item in sections_in:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip()
        if role not in SECTION_ROLES:
            role = "other"
        start = float(item.get("start_seconds") or 0)
        end = float(item.get("end_seconds") or start)
        if end < start:
            end = start
        devices_raw = item.get("devices") or []
        if not isinstance(devices_raw, list):
            devices_raw = []
        devices = [d for d in (str(x).strip() for x in devices_raw) if d in HOOK_DEVICES][:3]
        quote = str(item.get("evidence_quote") or "").strip()
        function_text = str(item.get("function_text") or "").strip()
        if not quote:
            quote = "(no quote)" if role != "hook" else (function_text[:120] or "(no quote)")
        ev_start = item.get("evidence_start")
        ev_end = item.get("evidence_end")
        pct = ((end - start) / duration * 100.0) if duration > 0 else None
        sections.append(
            {
                "role": role,
                "start_seconds": start,
                "end_seconds": end,
                "pct_duration": pct,
                "function_text": function_text,
                "devices": devices,
                "evidence_quote": quote,
                "evidence_start": float(ev_start) if ev_start is not None else None,
                "evidence_end": float(ev_end) if ev_end is not None else None,
            }
        )

    sections.sort(key=lambda s: (s["start_seconds"], s["end_seconds"]))
    return {
        "archetype": archetype,
        "archetype_rationale": rationale,
        "sections": sections,
        "timing": derive_timing(sections),
    }
