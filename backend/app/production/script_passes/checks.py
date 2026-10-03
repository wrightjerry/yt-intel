"""Claim map, originality (soft-fail), and voice/rhythm passes."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import (
    CLAIM_SUPPORTED,
    CLAIM_VERIFIED,
    PROMPT_SCRIPT_CLAIM_CHECK,
    PROMPT_SCRIPT_ORIGINALITY,
    PROMPT_SCRIPT_VOICE,
)
from app.production.openai_client import parse_json_object
from app.production.script import normalize_beat


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def run_claim_check(
    *,
    client: Completer,
    settings: Settings,
    beats: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> dict[str, Any]:
    usable = {str(c["id"]): c for c in claims}
    system = (
        "Map material factual statements in the script to claim IDs. Return JSON: "
        "{\"mappings\":[{\"beat_id\",\"excerpt\",\"claim_id\",\"status\","
        "\"framing_ok\":bool}], \"unsupported\":[{\"beat_id\",\"excerpt\",\"note\"}], "
        "\"blocked\":bool, \"summary\":string}. "
        "status must be one of verified|supported_inference|disputed|unsupported|outdated|none. "
        "If a factual bridge has no matching claim, put it in unsupported and set blocked=true. "
        "supported_inference must have framing_ok true only if language marks it as inference."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_CLAIM_CHECK,
            "claims": [
                {
                    "id": c["id"],
                    "claim_text": c.get("claim_text"),
                    "status": c.get("status"),
                }
                for c in claims
            ],
            "beats": [
                {
                    "id": b.get("id"),
                    "narration": b.get("narration"),
                    "claim_ids": b.get("claim_ids"),
                    "beat_role": b.get("beat_role"),
                }
                for b in beats
            ],
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    unsupported = data.get("unsupported") if isinstance(data.get("unsupported"), list) else []
    mappings = data.get("mappings") if isinstance(data.get("mappings"), list) else []

    # Local enforcement: drop unknown claim ids already done in normalize; count statuses
    verified_used = 0
    inference_used = 0
    for m in mappings:
        if not isinstance(m, dict):
            continue
        cid = str(m.get("claim_id") or "")
        c = usable.get(cid)
        st = (c or {}).get("status") or m.get("status")
        if st == CLAIM_VERIFIED:
            verified_used += 1
        elif st == CLAIM_SUPPORTED:
            inference_used += 1

    blocked = bool(data.get("blocked")) or len(unsupported) > 0
    return {
        "mappings": mappings,
        "unsupported": unsupported,
        "blocked": blocked,
        "verified_claims_used": verified_used,
        "supported_inferences_used": inference_used,
        "summary": data.get("summary"),
        "_usage": usage,
    }


def run_originality_check(
    *,
    client: Completer,
    settings: Settings,
    beats: list[dict[str, Any]],
    competitor_analysis: dict | None,
    architect: dict[str, Any],
) -> dict[str, Any]:
    if not competitor_analysis:
        return {
            "soft_pass": True,
            "status": "soft_fail_no_competitor_data",
            "notes": ["No competitor_analysis_json available; originality soft-passed."],
            "similarity_flags": [],
        }

    system = (
        "Check originality vs competitor intelligence. Topic overlap is OK; "
        "expression copying is not. Return JSON: "
        "{\"status\":\"pass|soft_pass|fail\",\"similarity_flags\":[{\"kind\",\"note\"}], "
        "\"notes\":[string]}. "
        "Compare hooks, examples, analogies, chapter progression, distinctive phrasing. "
        "You only have competitor analysis/titles — not full transcripts — so prefer soft_pass "
        "when evidence is thin rather than false fails."
    )
    sample = [
        {"id": b.get("id"), "narration": (b.get("narration") or "")[:280], "beat_role": b.get("beat_role")}
        for b in beats[:20]
    ]
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_ORIGINALITY,
            "central_question": architect.get("central_question"),
            "competitor_analysis": competitor_analysis,
            "sample_beats": sample,
        },
        ensure_ascii=False,
    )
    try:
        text, usage = client.complete_json(
            system=system, user=user, model=settings.production_llm_model
        )
        data = parse_json_object(text)
        status = str(data.get("status") or "soft_pass").lower()
        if status not in {"pass", "soft_pass", "fail"}:
            status = "soft_pass"
        return {
            "soft_pass": status != "fail",
            "status": status,
            "similarity_flags": data.get("similarity_flags") or [],
            "notes": data.get("notes") or [],
            "_usage": usage,
        }
    except Exception as exc:
        return {
            "soft_pass": True,
            "status": "soft_fail_error",
            "notes": [f"Originality check error: {exc}"[:300]],
            "similarity_flags": [],
        }


def run_voice_rhythm(
    *,
    client: Completer,
    settings: Settings,
    beats: list[dict[str, Any]],
    usable_claim_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    system = (
        "Optimize narration for Victoria (ElevenLabs) spoken delivery. Return JSON: "
        "{\"beats\":[...full beat list...], \"notes\":[string]}. "
        "Fix: sentence length, breathing opportunities, number pronunciation, "
        "company-name clarity, awkward punctuation, tongue-twisters, overly written language. "
        "Keep meaning and claim_ids. Do not pad. Sound like explaining something fascinating "
        "to one intelligent viewer."
    )
    if settings.product_voice_notes.strip():
        system += f" Notes: {settings.product_voice_notes.strip()[:800]}"

    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_VOICE,
            "beats": beats,
        },
        ensure_ascii=False,
    )
    text, usage = client.complete_json(
        system=system, user=user, model=settings.production_llm_model
    )
    data = parse_json_object(text)
    patched = data.get("beats") or []
    if not isinstance(patched, list) or len(patched) < max(3, len(beats) // 2):
        return beats, {"changed": False, "reason": "voice_pass_rejected", "notes": []}

    out: list[dict[str, Any]] = []
    for i, raw in enumerate(patched):
        if not isinstance(raw, dict):
            continue
        base = beats[i] if i < len(beats) else {}
        nb = normalize_beat({**base, **raw}, usable_claim_ids=usable_claim_ids, index=i)
        if nb:
            out.append(nb)
    if len(out) < max(3, len(beats) // 2):
        return beats, {"changed": False, "reason": "normalize_collapsed", "notes": []}
    return out, {
        "changed": True,
        "notes": data.get("notes") or [],
        "_usage": usage,
    }
