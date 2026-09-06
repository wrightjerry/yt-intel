from app.comments.merge import merge_threads_by_id


def _thread(cid: str, likes: int) -> dict:
    return {
        "id": f"t-{cid}",
        "snippet": {
            "videoId": "v",
            "totalReplyCount": 0,
            "topLevelComment": {
                "id": cid,
                "snippet": {"textDisplay": cid, "likeCount": likes},
            },
        },
    }


def test_union_of_relevance_and_time_without_duplicates():
    relevance = [_thread("a", 10), _thread("b", 5)]
    time_order = [_thread("b", 5), _thread("c", 1)]
    merged = merge_threads_by_id(relevance, time_order)
    ids = [t["snippet"]["topLevelComment"]["id"] for t in merged]
    assert ids == ["a", "b", "c"]


def test_empty_sides_are_ok():
    only = [_thread("a", 1)]
    assert len(merge_threads_by_id(only, [])) == 1
    assert merge_threads_by_id([], []) == []
