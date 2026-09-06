from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Any

import numpy as np

from app.comments.clean import normalize_comment_text

DEMAND_FAMILIES = ("request", "question", "missing")
ALL_FAMILIES = (*DEMAND_FAMILIES, "pushback")
COSINE_THRESHOLD = 0.82
EMBED_VERSION = "demand_v1"
CLUSTER_VERSION = "demand_v2"
VECTOR_DIM = 1024

FAMILY_COPY = {
    "request": "request",
    "question": "question",
    "missing": "missing",
    "pushback": "pushback",
}


def embedding_hash(family: str, text: str, model: str) -> str:
    body = normalize_comment_text(text)
    return hashlib.sha256(f"{EMBED_VERSION}\n{family}\n{model}\n{body}".encode("utf-8")).hexdigest()


def embed_payloads(classification: Any, comment: Any) -> list[tuple[str, str]]:
    labels = [lab for lab in (classification.labels or []) if lab and lab != "none"]
    if not labels:
        return []
    text = (getattr(comment, "text_raw", None) or "").strip()
    out: list[tuple[str, str]] = []
    if "topic_request" in labels:
        out.append(("request", (classification.topic or text).strip()))
    if "question" in labels:
        out.append(("question", (classification.question or text).strip()))
    if "missing_info" in labels:
        out.append(("missing", (classification.missing_info or text).strip()))
    if "correction" in labels or "disagreement" in labels:
        out.append(("pushback", text))
    return [(family, body) for family, body in out if body]


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = np.linalg.norm(a)
    nb = np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def cluster_by_cosine(
    ids: Sequence[str],
    vectors: Sequence[np.ndarray | list[float]],
    *,
    threshold: float = COSINE_THRESHOLD,
) -> list[list[str]]:
    if not ids:
        return []
    mats = [np.asarray(v, dtype=float) for v in vectors]
    parent = list(range(len(ids)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if _cosine(mats[i], mats[j]) >= threshold:
                union(i, j)
    buckets: dict[int, list[str]] = {}
    for i, cid in enumerate(ids):
        buckets.setdefault(find(i), []).append(cid)
    return list(buckets.values())


_WELLNESS = re.compile(
    r"\b(how are you|hope you are|hope things|are you (ok|okay|okey|fine)|"
    r"is everything (ok|okay|okey)|are you there|you okay)\b",
    re.I,
)
_CADENCE_PHRASE = re.compile(
    r"\b(last video|stop(ped)? uploading|where (he|she|they|u|you) went|"
    r"what happened to (this )?channel|coming back|new video any time|"
    r"are you coming back)\b",
    re.I,
)
_TOKEN = re.compile(r"[a-z0-9']+")
_GENERIC = {
    "a",
    "an",
    "the",
    "on",
    "in",
    "of",
    "to",
    "for",
    "at",
    "and",
    "or",
    "your",
    "you",
    "u",
    "we",
    "i",
    "us",
    "me",
    "my",
    "it",
    "its",
    "this",
    "that",
    "these",
    "those",
    "video",
    "videos",
    "vid",
    "vids",
    "content",
    "upload",
    "uploaded",
    "uploading",
    "post",
    "posted",
    "posting",
    "new",
    "more",
    "missing",
    "miss",
    "missed",
    "please",
    "pls",
    "plz",
    "bro",
    "man",
    "buddy",
    "channel",
    "youtube",
    "make",
    "making",
    "full",
    "where",
    "are",
    "is",
    "am",
    "was",
    "were",
    "be",
    "been",
    "being",
    "coming",
    "come",
    "back",
    "soon",
    "long",
    "time",
    "no",
    "not",
    "stop",
    "stopped",
    "stopping",
    "happen",
    "happened",
    "happening",
    "happend",
    "last",
    "ever",
    "any",
    "did",
    "do",
    "does",
    "why",
    "what",
    "when",
    "how",
    "who",
    "get",
    "getting",
    "got",
    "see",
    "seen",
    "hope",
    "fine",
    "ok",
    "okay",
    "okey",
    "there",
    "everything",
    "things",
    "going",
    "here",
    "about",
    "with",
}


def is_scored_demand_text(text: str | None) -> bool:
    """False for cadence ('upload more') and wellness ('how are you'). Named topics stay."""
    body = " ".join(str(text or "").split())
    if not body:
        return False
    if _WELLNESS.search(body) or _CADENCE_PHRASE.search(body):
        return False
    tokens = [t for t in _TOKEN.findall(body.lower()) if t not in _GENERIC and len(t) > 1]
    return bool(tokens)


def _author_key(member: dict[str, Any]) -> str:
    for key in ("author_channel_id", "author", "author_display_name"):
        value = str(member.get(key) or "").strip()
        if value:
            return value
    comment = member.get("comment")
    if comment is not None:
        for attr in ("author_channel_id", "author_display_name"):
            value = str(getattr(comment, attr, None) or "").strip()
            if value:
                return value
        cid = getattr(comment, "id", None)
        if cid:
            return f"comment:{cid}"
    return f"anon:{id(member)}"


def collapse_unique_authors(members: Sequence[dict[str, Any]]) -> dict[str, int]:
    """One person, one vote. Copies of the same author do not raise comment_count."""
    best: dict[str, dict[str, Any]] = {}
    for member in members:
        key = _author_key(member)
        like = int(member.get("likes") or 0)
        video_id = member.get("video_id")
        if video_id is None and member.get("comment") is not None:
            video_id = getattr(member["comment"], "video_id", None)
        prev = best.get(key)
        if prev is None:
            best[key] = {"likes": like, "videos": {video_id} if video_id else set()}
        else:
            prev["likes"] = max(int(prev["likes"]), like)
            if video_id:
                prev["videos"].add(video_id)
    videos: set[str] = set()
    likes = 0
    for row in best.values():
        likes += int(row["likes"])
        videos |= {v for v in row["videos"] if v}
    return {"authors": len(best), "likes": likes, "videos": len(videos)}


def collapse_members_by_author(members: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[str, dict[str, Any]] = {}
    for member in members:
        key = _author_key(member)
        like = int(member.get("likes") or 0)
        prev = best.get(key)
        if prev is None or like > int(prev.get("likes") or 0):
            best[key] = member
    return list(best.values())


def demand_score(*, comments: int, videos: int, likes: int) -> float:
    return math.log1p(comments) * 4.0 + math.log1p(videos) * 5.0 + math.log1p(max(likes, 0)) * 2.0


def minmax_scores(raw: Sequence[float]) -> list[float]:
    if not raw:
        return []
    if len(raw) == 1:
        return [50.0]
    lo = min(raw)
    hi = max(raw)
    if hi == lo:
        return [50.0 for _ in raw]
    return [round((v - lo) / (hi - lo) * 100.0, 1) for v in raw]


def cluster_title(members: Sequence[dict[str, Any]], *, max_len: int = 96) -> str:
    ranked = sorted(members, key=lambda m: (-int(m.get("likes") or 0), -len(str(m.get("text") or ""))))
    text = str((ranked[0].get("text") if ranked else "") or "").strip()
    text = " ".join(text.split())
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text or "Untitled cluster"


def related_wordings(members: Sequence[dict[str, Any]], *, limit: int = 3) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for row in sorted(members, key=lambda m: -int(m.get("likes") or 0)):
        text = " ".join(str(row.get("text") or "").split())
        key = normalize_comment_text(text).lower()
        if not text or key in seen:
            continue
        seen.add(key)
        if len(text) > 120:
            text = text[:119].rstrip() + "…"
        out.append(text)
        if len(out) >= limit:
            break
    return out
