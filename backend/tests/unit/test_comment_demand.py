import numpy as np

from app.comments.demand import (
    cluster_by_cosine,
    cluster_title,
    collapse_unique_authors,
    demand_score,
    embed_payloads,
    embedding_hash,
    is_scored_demand_text,
    minmax_scores,
    related_wordings,
)


class Cl:
    def __init__(self, labels, topic=None, question=None, missing_info=None):
        self.labels = labels
        self.topic = topic
        self.question = question
        self.missing_info = missing_info


class Cm:
    def __init__(self, text, likes=0):
        self.text_raw = text
        self.like_count = likes


def test_none_and_empty_labels_are_not_embedded():
    assert embed_payloads(Cl([]), Cm("ordinary chatter about the video")) == []
    assert embed_payloads(Cl(["none"]), Cm("ordinary chatter about the video")) == []


def test_request_uses_topic_extract():
    rows = embed_payloads(
        Cl(["topic_request"], topic="PE funeral homes"),
        Cm("please cover PE buying funeral homes next"),
    )
    assert rows == [("request", "PE funeral homes")]


def test_falls_back_to_comment_text_when_extract_missing():
    rows = embed_payloads(Cl(["question"]), Cm("Who owns the funeral chains?"))
    assert rows == [("question", "Who owns the funeral chains?")]


def test_pushback_from_correction_or_disagreement():
    assert embed_payloads(Cl(["correction"]), Cm("the date is wrong"))[0][0] == "pushback"
    assert embed_payloads(Cl(["disagreement"]), Cm("I reject the thesis"))[0][0] == "pushback"


def test_multi_label_emits_one_payload_per_family():
    rows = embed_payloads(
        Cl(["topic_request", "question"], topic="bots", question="why so many bots?"),
        Cm("please expose bot comments, why are they everywhere?"),
    )
    assert {f for f, _ in rows} == {"request", "question"}


def test_embedding_hash_changes_with_text_or_model():
    a = embedding_hash("request", "PE funeral", "voyage-4")
    b = embedding_hash("request", "PE funeral!", "voyage-4")
    c = embedding_hash("request", "PE funeral", "voyage-4-lite")
    assert a != b
    assert a != c
    assert a == embedding_hash("request", "PE funeral", "voyage-4")


def test_cluster_merges_near_duplicates_not_orthogonal():
    a = np.array([1.0, 0.0, 0.0])
    b = np.array([0.98, 0.2, 0.0])
    c = np.array([0.0, 0.0, 1.0])
    groups = cluster_by_cosine(["a", "b", "c"], [a, b, c], threshold=0.85)
    grouped = {frozenset(g) for g in groups}
    assert frozenset({"a", "b"}) in grouped
    assert frozenset({"c"}) in grouped


def test_demand_score_rises_with_videos_and_likes():
    low = demand_score(comments=5, videos=1, likes=2)
    high = demand_score(comments=5, videos=8, likes=200)
    assert high > low


def test_minmax_is_0_100_and_stable_for_one():
    assert minmax_scores([3.0, 9.0, 6.0]) == [0.0, 100.0, 50.0]
    assert minmax_scores([4.0]) == [50.0]


def test_cluster_title_prefers_liked_extract():
    members = [
        {"text": "cover PE", "likes": 2},
        {"text": "Private equity ownership of funeral homes", "likes": 40},
        {"text": "pe funeral?", "likes": 1},
    ]
    assert cluster_title(members) == "Private equity ownership of funeral homes"


def test_related_wordings_are_distinct_short_list():
    members = [
        {"text": "PE funeral homes", "likes": 10},
        {"text": "PE funeral homes", "likes": 3},
        {"text": "Who owns the funeral chains?", "likes": 8},
        {"text": "Could you cover PE buying funeral companies?", "likes": 6},
    ]
    words = related_wordings(members, limit=3)
    assert "PE funeral homes" in words
    assert len(words) <= 3
    assert len(words) == len(set(words))


def test_cadence_and_wellness_are_not_scored_demand():
    assert is_scored_demand_text("new video") is False
    assert is_scored_demand_text("missing videos") is False
    assert is_scored_demand_text("upload a video") is False
    assert is_scored_demand_text("I hope you are fine") is False
    assert is_scored_demand_text("how are you man?") is False
    assert is_scored_demand_text("why did u stop uploading videos") is False
    assert is_scored_demand_text("was MM last video?") is False
    assert is_scored_demand_text("Was wondering where he went") is False


def test_named_topics_stay_on_the_demand_board():
    assert is_scored_demand_text("nvidia") is True
    assert is_scored_demand_text("blackrock or warren buffet") is True
    assert is_scored_demand_text("history of WWE") is True
    assert is_scored_demand_text('expose the "bot" comments on popular channels') is True
    assert is_scored_demand_text("full video on this topic") is True
    assert is_scored_demand_text("the part where the ads get worse") is True


def test_duplicate_comments_count_as_one_person():
    members = [
        {"author": "spam", "likes": 0, "video_id": "v1", "text": "nvidia"},
        {"author": "spam", "likes": 0, "video_id": "v1", "text": "nvidia"},
        {"author": "spam", "likes": 0, "video_id": "v1", "text": "nvidia"},
    ]
    stats = collapse_unique_authors(members)
    assert stats["authors"] == 1
    assert stats["likes"] == 0
    assert stats["videos"] == 1


def test_two_authors_on_same_ticker_are_two_people_and_keep_best_likes():
    members = [
        {"author": "a", "likes": 0, "video_id": "v1", "text": "blackrock"},
        {"author": "a", "likes": 0, "video_id": "v1", "text": "blackrock"},
        {"author": "b", "likes": 1, "video_id": "v1", "text": "blackrock or warren buffet"},
    ]
    stats = collapse_unique_authors(members)
    assert stats["authors"] == 2
    assert stats["likes"] == 1
    assert demand_score(comments=stats["authors"], videos=stats["videos"], likes=stats["likes"]) > demand_score(
        comments=1, videos=1, likes=0
    )
