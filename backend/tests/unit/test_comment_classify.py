from app.comments.classify import (
    ALLOWED_LABELS,
    BATCH_SIZE,
    PER_VIDEO_CAP,
    PROMPT_VERSION,
    chunks,
    content_hash,
    ineligibility_reason,
    is_eligible,
    parse_model_results,
    select_for_classification,
    summarize_visibility,
    visibility_for_comment,
)


class C:
    def __init__(self, text, *, is_reply=False, likes=0, youtube_id="x"):
        self.text_raw = text
        self.text_normalized = None
        self.is_reply = is_reply
        self.like_count = likes
        self.youtube_comment_id = youtube_id
        self.id = youtube_id


def test_skips_short_and_emoji_noise():
    assert is_eligible(C("first")) is False
    assert is_eligible(C("🔥🔥🔥")) is False
    assert is_eligible(C("Please cover the private credit collapse next")) is True


def test_skips_replies_unless_liked():
    text = "You missed the FDIC coverage limit in this segment."
    assert is_eligible(C(text, is_reply=True, likes=0)) is False
    assert is_eligible(C(text, is_reply=True, likes=5)) is True


def test_hash_changes_with_text_or_prompt_version():
    a = content_hash("hello", PROMPT_VERSION)
    b = content_hash("hello!", PROMPT_VERSION)
    c = content_hash("hello", "classify_v2")
    assert a != b
    assert a != c
    assert a == content_hash("hello", PROMPT_VERSION)


def test_select_prefers_liked_top_level_when_capped():
    rows = [C(f"Please cover topic number {i} in depth", likes=i, youtube_id=str(i)) for i in range(10)]
    picked = select_for_classification(rows, already_hashed=set(), cap=3)
    assert [c.youtube_comment_id for c in picked] == ["9", "8", "7"]


def test_select_sends_every_comment_including_short():
    short = C("first", youtube_id="s")
    long = C("Please cover private credit collapse next quarter", youtube_id="l", likes=2)
    picked = select_for_classification([short, long], already_hashed=set())
    assert {c.youtube_comment_id for c in picked} == {"s", "l"}
    assert PER_VIDEO_CAP is None


def test_skips_unchanged_hash():
    comment = C("Please cover regional bank runs next quarter")
    digest = content_hash(comment.text_raw, PROMPT_VERSION)
    picked = select_for_classification([comment], already_hashed={digest}, cap=10)
    assert picked == []


def test_chunks_batch_size():
    parts = list(chunks(list(range(37)), 15))
    assert [len(p) for p in parts] == [15, 15, 7]
    default = list(chunks(list(range(120))))
    assert [len(p) for p in default] == [50, 50, 20]
    assert BATCH_SIZE == 50


def test_parse_keeps_only_allowed_labels_and_does_not_rewrite_text():
    raw = {
        "results": [
            {
                "id": "Ug1",
                "labels": ["question", "spam", "topic_request"],
                "topic": "private credit",
                "question": "What happens to retail deposits?",
                "missing_info": None,
            }
        ]
    }
    parsed = parse_model_results(raw)
    assert parsed[0]["id"] == "Ug1"
    assert parsed[0]["labels"] == ["question", "topic_request"]
    assert "spam" not in parsed[0]["labels"]
    assert set(parsed[0]["labels"]).issubset(ALLOWED_LABELS)
    assert "text" not in parsed[0]


def test_ineligibility_reason_short_emoji_reply():
    assert ineligibility_reason(C("first")) == "too_short"
    assert ineligibility_reason(C("🔥" * 30)) == "no_letters"
    text = "You missed the FDIC coverage limit in this segment."
    assert ineligibility_reason(C(text, is_reply=True, likes=0)) == "reply"
    assert ineligibility_reason(C(text)) is None


def test_visibility_labeled_none_and_not_sent():
    keep = C("Please cover private credit collapse next quarter")
    assert visibility_for_comment(keep, labels=["question"], video_classified=True) == {
        "classify_state": "labeled",
        "skip_reason": None,
    }
    assert visibility_for_comment(keep, labels=[], video_classified=True) == {
        "classify_state": "none",
        "skip_reason": None,
    }
    assert visibility_for_comment(C("first"), labels=None, video_classified=True) == {
        "classify_state": "not_sent",
        "skip_reason": "not_classified",
    }
    assert visibility_for_comment(keep, labels=None, video_classified=True) == {
        "classify_state": "not_sent",
        "skip_reason": "not_classified",
    }
    assert visibility_for_comment(keep, labels=None, video_classified=False) == {
        "classify_state": "not_sent",
        "skip_reason": "not_classified",
    }


def test_summary_counts_states_and_labels():
    rows = [
        {"classify_state": "labeled", "skip_reason": None, "labels": ["question", "topic_request"]},
        {"classify_state": "labeled", "skip_reason": None, "labels": ["question"]},
        {"classify_state": "none", "skip_reason": None, "labels": []},
        {"classify_state": "not_sent", "skip_reason": "not_classified", "labels": []},
        {"classify_state": "not_sent", "skip_reason": "not_classified", "labels": []},
    ]
    summary = summarize_visibility(rows)
    assert summary["stored"] == 5
    assert summary["classified"] == 3
    assert summary["labeled"] == 2
    assert summary["none"] == 1
    assert summary["not_sent"] == 2
    assert summary["skip_reasons"] == {"not_classified": 2}
    assert summary["labels"]["question"] == 2
    assert summary["labels"]["topic_request"] == 1
