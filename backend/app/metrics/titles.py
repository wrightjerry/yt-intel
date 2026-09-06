from __future__ import annotations

from dataclasses import dataclass
import re

NEGATIVE_WORDS = frozenset(
    {
        "fail",
        "failing",
        "failed",
        "failure",
        "collapse",
        "collapsed",
        "crash",
        "crashed",
        "scandal",
        "fraud",
        "lie",
        "lies",
        "dark",
        "death",
        "dead",
        "dying",
        "broke",
        "bankrupt",
        "crisis",
        "disaster",
        "destroyed",
        "ruin",
        "ruined",
        "warning",
        "danger",
        "exposed",
        "scam",
        "corrupt",
        "corruption",
        "lost",
        "loss",
        "worst",
        "terrible",
        "problem",
        "decline",
        "declining",
    }
)

POSITIVE_WORDS = frozenset(
    {
        "success",
        "successful",
        "win",
        "winning",
        "unstoppable",
        "best",
        "great",
        "genius",
        "boom",
        "booming",
        "rich",
        "wealth",
        "wealthy",
        "profit",
        "profitable",
        "growth",
        "growing",
        "record",
        "legendary",
        "brilliant",
        "masterclass",
        "empire",
        "rise",
        "rising",
        "soaring",
        "incredible",
        "amazing",
    }
)

_CURRENCY_RE = re.compile(
    r"[$€£¥]|usd|\b(?:\d+(?:\.\d+)?\s*)(?:k|m|b|mn|bn|million|billion)\b",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"\d")
_LEADING_QUESTION = re.compile(
    r"^(who|what|why|how|when|where|is|are|can|should|will|did|does|do)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TitleFeatures:
    title_length: int
    title_word_count: int
    title_contains_number: bool
    title_contains_currency: bool
    title_contains_question: bool
    title_contains_negative_language: bool
    title_contains_positive_language: bool


def analyze_title(title: str | None) -> TitleFeatures:
    text = title or ""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    tokens = {re.sub(r"[^a-z0-9]", "", w.lower()) for w in words if w}
    return TitleFeatures(
        title_length=len(text),
        title_word_count=len(words),
        title_contains_number=bool(_NUMBER_RE.search(text)),
        title_contains_currency=bool(_CURRENCY_RE.search(text)),
        title_contains_question=("?" in text) or bool(_LEADING_QUESTION.search(text.strip())),
        title_contains_negative_language=bool(tokens & NEGATIVE_WORDS),
        title_contains_positive_language=bool(tokens & POSITIVE_WORDS),
    )
