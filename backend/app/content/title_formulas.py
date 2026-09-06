from __future__ import annotations

import re
from typing import Literal

from app.metrics.titles import analyze_title

FORMULA_VERSION = "title_formula_v1"

FORMULAS = frozenset(
    {
        "every_level",
        "pov_i",
        "how_to",
        "number_list",
        "exposed_warning",
        "vs_contrast",
        "currency_stakes",
        "question",
        "other",
    }
)

ALIGNED_ARCHETYPES: dict[str, frozenset[str]] = {
    "every_level": frozenset({"ladder"}),
    "pov_i": frozenset({"pov_regret", "origin_story"}),
    "exposed_warning": frozenset({"warning", "hidden_mechanics"}),
    "how_to": frozenset({"playbook"}),
    "number_list": frozenset({"ladder", "playbook", "case_breakdown"}),
    "currency_stakes": frozenset({"hidden_mechanics", "case_breakdown", "warning"}),
    "question": frozenset({"myth_bust", "hidden_mechanics"}),
    "vs_contrast": frozenset({"myth_bust", "case_breakdown"}),
}

_EVERY_LEVEL = re.compile(r"every\s+level(?:\s+of)?\b", re.I)
_POV_I = re.compile(r"^(?:i|i've|i'm|my|pov)\b", re.I)
_HOW_TO = re.compile(r"\b(?:how\s+to|the\s+way\s+to|ways\s+to)\b", re.I)
_NUMBER_LIST = re.compile(
    r"^\d|\b\d+\s+(?:things|ways|levels|types|steps|reasons|secrets)\b",
    re.I,
)
_EXPOSED = re.compile(
    r"\b(?:exposed|warning|scandal|scam|fraud|truth\s+about|dark\s+side|collapse)\b",
    re.I,
)
_VS = re.compile(r"\s+vs\.?\s+|\s+versus\s+", re.I)
_LEADING_Q = re.compile(
    r"^(?:who|what|why|how|when|where|is|are|can|should|will|did|does|do)\b",
    re.I,
)

Alignment = Literal["aligned", "mismatch", "unknown"]


def classify_title(title: str | None) -> str:
    text = (title or "").strip()
    if not text:
        return "other"
    if _EVERY_LEVEL.search(text):
        return "every_level"
    if _POV_I.match(text):
        return "pov_i"
    if _HOW_TO.search(text):
        return "how_to"
    if _NUMBER_LIST.search(text):
        return "number_list"
    if _EXPOSED.search(text):
        return "exposed_warning"
    if _VS.search(text):
        return "vs_contrast"
    feats = analyze_title(text)
    if feats.title_contains_currency:
        return "currency_stakes"
    if feats.title_contains_question or _LEADING_Q.match(text):
        return "question"
    return "other"


def alignment_for(formula: str, archetype: str | None) -> Alignment:
    if formula == "other" or not archetype:
        return "unknown"
    allowed = ALIGNED_ARCHETYPES.get(formula)
    if not allowed:
        return "unknown"
    if archetype in allowed:
        return "aligned"
    return "mismatch"
