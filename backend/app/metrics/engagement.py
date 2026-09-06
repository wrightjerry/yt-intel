from __future__ import annotations


def likes_per_1000(like_count: int | None, view_count: int | None) -> float | None:
    if like_count is None or view_count is None or view_count <= 0:
        return None
    return 1000.0 * like_count / view_count


def comments_per_1000(comment_count: int | None, view_count: int | None) -> float | None:
    if comment_count is None or view_count is None or view_count <= 0:
        return None
    return 1000.0 * comment_count / view_count


def engagement_proxy(
    *,
    likes: int | None,
    comments: int | None,
    views: int | None,
) -> float | None:
    """Proxy only. Missing likes/comments are treated as 0 inside this formula."""
    if views is None or views <= 0:
        return None
    return 1000.0 * ((likes or 0) + (comments or 0)) / views
