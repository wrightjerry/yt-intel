from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence
from typing import Any

from app.comments.clean import normalize_comment_text

PROMPT_VERSION = "classify_v1"
BATCH_SIZE = 50
PER_VIDEO_CAP = None
MIN_CHARS = 24
REPLY_MIN_LIKES = 5

ALLOWED_LABELS = frozenset(
    {
        "topic_request",
        "question",
        "missing_info",
        "correction",
        "disagreement",
        "insider_claim",
        "none",
    }
)

_LETTER = re.compile(r"[A-Za-z]")


def content_hash(text: str, prompt_version: str) -> str:
    body = normalize_comment_text(text)
    return hashlib.sha256(f"{prompt_version}\n{body}".encode("utf-8")).hexdigest()


def ineligibility_reason(comment: Any) -> str | None:
    text = normalize_comment_text(getattr(comment, "text_normalized", None) or getattr(comment, "text_raw", "") or "")
    if len(text) < MIN_CHARS:
        return "too_short"
    if not _LETTER.search(text):
        return "no_letters"
    if getattr(comment, "is_reply", False) and int(getattr(comment, "like_count", 0) or 0) < REPLY_MIN_LIKES:
        return "reply"
    return None


def is_eligible(comment: Any) -> bool:
    return ineligibility_reason(comment) is None


def visibility_for_comment(
    comment: Any,
    *,
    labels: list[str] | None,
    video_classified: bool,
) -> dict[str, Any]:
    if labels is not None:
        cleaned = [lab for lab in labels if lab]
        return {
            "classify_state": "labeled" if cleaned else "none",
            "skip_reason": None,
        }
    return {"classify_state": "not_sent", "skip_reason": "not_classified"}


def summarize_visibility(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    skip_reasons: dict[str, int] = {}
    label_counts: dict[str, int] = {}
    labeled = 0
    none = 0
    not_sent = 0
    for row in rows:
        state = row.get("classify_state")
        if state == "labeled":
            labeled += 1
        elif state == "none":
            none += 1
        elif state == "not_sent":
            not_sent += 1
            reason = row.get("skip_reason")
            if reason:
                skip_reasons[reason] = skip_reasons.get(reason, 0) + 1
        for lab in row.get("labels") or []:
            label_counts[lab] = label_counts.get(lab, 0) + 1
    return {
        "stored": len(rows),
        "classified": labeled + none,
        "labeled": labeled,
        "none": none,
        "not_sent": not_sent,
        "skip_reasons": skip_reasons,
        "labels": label_counts,
    }


def select_for_classification(
    comments: Sequence[Any],
    *,
    already_hashed: set[str],
    cap: int | None = PER_VIDEO_CAP,
    prompt_version: str = PROMPT_VERSION,
) -> list[Any]:
    selected = []
    for comment in comments:
        digest = content_hash(getattr(comment, "text_raw", "") or "", prompt_version)
        if digest in already_hashed:
            continue
        selected.append(comment)
    selected.sort(
        key=lambda c: (
            0 if not getattr(c, "is_reply", False) else 1,
            -int(getattr(c, "like_count", 0) or 0),
        )
    )
    if cap is None:
        return selected
    return selected[:cap]


def chunks(items: Sequence[Any], size: int = BATCH_SIZE) -> Iterable[list[Any]]:
    for i in range(0, len(items), size):
        yield list(items[i : i + size])


def parse_model_results(payload: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in payload.get("results") or []:
        if not isinstance(row, dict):
            continue
        cid = str(row.get("id") or "").strip()
        if not cid:
            continue
        raw_labels = row.get("labels") or []
        labels = [lab for lab in raw_labels if lab in ALLOWED_LABELS and lab != "none"]
        if not labels and "none" in raw_labels:
            labels = []
        out.append(
            {
                "id": cid,
                "labels": labels,
                "topic": _clip(row.get("topic")),
                "question": _clip(row.get("question")),
                "missing_info": _clip(row.get("missing_info")),
            }
        )
    return out


def parse_model_text(text: str) -> list[dict[str, Any]]:
    blob = text.strip()
    if blob.startswith("```"):
        blob = re.sub(r"^```(?:json)?\s*", "", blob)
        blob = re.sub(r"\s*```$", "", blob)
    try:
        payload = json.loads(blob)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, dict):
        return []
    return parse_model_results(payload)


def _clip(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
