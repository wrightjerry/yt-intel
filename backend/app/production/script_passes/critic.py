"""Independent Claude critic + OpenAI targeted revision."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings
from app.production.constants import PROMPT_SCRIPT_CRITIC, PROMPT_SCRIPT_REVISE
from app.production.openai_client import parse_json_object
from app.production.script import normalize_beat
from app.production.script_passes.helpers import group_beats_by_chapter


class Completer(Protocol):
    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        ...


def _critic_system() -> str:
    return (
        "You are an independent critic. ATTACK this documentary script. Do not improve it — "
        "find problems. Return ONLY a raw JSON object (no markdown fences, no ```). "
        "Schema: {\"findings\":[{\"severity\":\"unsupported_reasoning|"
        "exaggeration|repetition|misleading_framing|competitor_similarity|boring|"
        "unexplained_assumption|other\",\"severity\":\"high|medium|low\",\"beat_ids\":[],"
        "\"note\":string}], \"summary\":string}. "
        "Be specific. Prefer fewer high-signal findings over nitpicks. "
        "Flag motive claims without evidence, unlabeled fictional characters, "
        "outdated policy premises, and unsupported numeric assertions."
    )


def _normalize_finding(raw: dict[str, Any]) -> dict[str, Any]:
    sev = str(raw.get("severity") or raw.get("level") or raw.get("severity_level") or "medium").lower()
    if sev not in {"high", "medium", "low"}:
        sev = "medium"
    return {
        "severity": str(raw.get("severity") or "other"),
        "severity": sev,
        "beat_ids": raw.get("beat_ids") or [],
        "note": str(raw.get("note") or "")[:800],
    }


def run_critic(
    *,
    critic_client: Completer | None,
    settings: Settings,
    beats: list[dict[str, Any]],
    architect: dict[str, Any],
    competitor_analysis: dict | None,
) -> dict[str, Any]:
    if critic_client is None or not (settings.anthropic_api_key or "").strip():
        return {
            "skipped": True,
            "reason": "critic_skipped_no_anthropic",
            "findings": [],
            "summary": "Claude critic skipped — ANTHROPIC_API_KEY not set.",
        }

    model = settings.critic_llm_model
    findings: list[dict[str, Any]] = []
    summaries: list[str] = []

    chapters = group_beats_by_chapter(beats)
    # Chapter-wise to avoid 120s timeout on full 20-min scripts
    for ch in chapters:
        payload_beats = ch["beats"]
        user = json.dumps(
            {
                "prompt_version": PROMPT_SCRIPT_CRITIC,
                "chapter_id": ch.get("chapter_id"),
                "chapter_title": ch.get("chapter_title"),
                "central_question": architect.get("central_question"),
                "core_thesis": architect.get("core_thesis"),
                "competitor_analysis": competitor_analysis,
                "beats": payload_beats,
            },
            ensure_ascii=False,
        )
        try:
            text, _usage = critic_client.complete_json(
                system=_critic_system(), user=user, model=model
            )
            data = parse_json_object(text)
            for f in data.get("findings") or []:
                if isinstance(f, dict):
                    findings.append(_normalize_finding(f))
            if data.get("summary"):
                summaries.append(str(data["summary"])[:500])
        except Exception as exc:  # soft-continue per chapter — mark HIGH so revision still runs
            findings.append(
                {
                    "severity": "other",
                    "severity": "high",
                    "beat_ids": [b.get("id") for b in payload_beats if b.get("id")][:8],
                    "note": (
                        f"Critic chapter parse/API failed for "
                        f"{ch.get('chapter_id')}: {exc}. Re-check this chapter for "
                        "unsupported claims, motive language, and repetition."
                    )[:500],
                }
            )

    return {
        "skipped": False,
        "model": model,
        "findings": findings,
        "findings_count": len(findings),
        "summary": " | ".join(summaries)[:2000],
    }


def run_targeted_revision(
    *,
    client: Completer,
    settings: Settings,
    beats: list[dict[str, Any]],
    critic_report: dict[str, Any],
    usable_claim_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if critic_report.get("skipped") or not critic_report.get("findings"):
        return beats, {"revised": False, "reason": "no_critic_findings"}

    # Only act on high/medium findings
    actionable = [
        f
        for f in critic_report.get("findings") or []
        if isinstance(f, dict) and str(f.get("severity") or "").lower() in {"high", "medium"}
    ]
    if not actionable:
        return beats, {"revised": False, "reason": "only_low_severity"}

    system = (
        "You revise a documentary script based on an independent critic's findings. "
        "Return JSON: {\"beats\":[...full revised beat list...]}. "
        "Make TARGETED fixes only. Preserve claim grounding. Do not pad. "
        "Do not introduce unsupported facts."
    )
    user = json.dumps(
        {
            "prompt_version": PROMPT_SCRIPT_REVISE,
            "findings": actionable[:40],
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
        return beats, {"revised": False, "reason": "revision_rejected_too_few_beats"}

    out: list[dict[str, Any]] = []
    for i, raw in enumerate(patched):
        if not isinstance(raw, dict):
            continue
        base = beats[i] if i < len(beats) else {}
        nb = normalize_beat({**base, **raw}, usable_claim_ids=usable_claim_ids, index=i)
        if nb:
            out.append(nb)
    if len(out) < max(3, len(beats) // 2):
        return beats, {"revised": False, "reason": "normalize_collapsed"}
    return out, {"revised": True, "findings_applied": len(actionable), "_usage": usage}
