from __future__ import annotations


def _comment_id(thread: dict) -> str:
    top = (thread.get("snippet") or {}).get("topLevelComment") or {}
    return str(top.get("id") or thread.get("id") or "")


def merge_threads_by_id(*groups: list[dict]) -> list[dict]:
    """Union comment threads. First occurrence wins so relevance order is kept."""
    seen: dict[str, dict] = {}
    order: list[str] = []
    for group in groups:
        for thread in group:
            cid = _comment_id(thread)
            if not cid or cid in seen:
                continue
            seen[cid] = thread
            order.append(cid)
    return [seen[cid] for cid in order]
