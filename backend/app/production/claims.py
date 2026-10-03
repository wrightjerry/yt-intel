"""Claim normalization — script_usable only with evidence + good status."""

from __future__ import annotations

from typing import Any

from app.production.constants import SCRIPT_USABLE_STATUSES


def normalize_claim(raw: dict[str, Any], *, known_source_ids: set[str]) -> dict[str, Any] | None:
    text = (raw.get("claim_text") or raw.get("claim") or "").strip()
    if not text:
        return None
    status = str(raw.get("status") or "unsupported").strip().lower()
    evidence = []
    for ev in raw.get("evidence") or raw.get("supporting_sources") or []:
        if not isinstance(ev, dict):
            continue
        sid = ev.get("source_id")
        if not sid or str(sid) not in known_source_ids:
            continue
        evidence.append(
            {
                "source_id": str(sid),
                "excerpt": (ev.get("excerpt") or "")[:500] or None,
                "note": ev.get("note"),
            }
        )
    contradicting = []
    for ev in raw.get("contradicting_sources") or raw.get("contradicting") or []:
        if not isinstance(ev, dict):
            continue
        sid = ev.get("source_id")
        contradicting.append(
            {
                "source_id": sid,
                "excerpt": (ev.get("excerpt") or "")[:500] or None,
                "note": ev.get("note"),
            }
        )

    script_usable = bool(raw.get("script_usable"))
    if status not in SCRIPT_USABLE_STATUSES or not evidence:
        script_usable = False

    confidence = raw.get("confidence")
    try:
        confidence_f = float(confidence) if confidence is not None else None
    except (TypeError, ValueError):
        confidence_f = None
    if confidence_f is not None:
        confidence_f = max(0.0, min(100.0, confidence_f))

    return {
        "claim_text": text[:2000],
        "claim_type": str(raw.get("claim_type") or "fact")[:32],
        "status": status[:32],
        "confidence": confidence_f,
        "script_usable": script_usable,
        "evidence_json": evidence,
        "contradicting_json": contradicting,
    }
