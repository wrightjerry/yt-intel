from app.thumbnails.cohorts import summarize_thumb_cohort, token_overlap, tokenize


def test_tokenize_basic():
    assert tokenize("Hello, World!") == {"hello", "world"}
    assert tokenize("") == set()
    assert tokenize(None) == set()


def test_token_overlap_jaccard():
    assert token_overlap("rich money tips", "rich tips") == 2 / 3
    assert token_overlap("abc", "") == 0.0
    assert token_overlap("", "abc") == 0.0
    assert token_overlap(None, "x") == 0.0


def test_summarize_empty_null_rates():
    out = summarize_thumb_cohort([])
    assert out["n"] == 0
    assert out["face_rate"] is None
    assert out["conflict_rate"] is None
    assert out["videos"] == []


def test_summarize_rates_and_modes():
    rows = [
        {
            "face_present": True,
            "logo_present": False,
            "numbers_present": True,
            "currency_present": False,
            "text_word_count": 4,
            "text_density": "moderate",
            "primary_archetype": "before_after",
            "layout": "split_screen",
            "primary_emotion": "shock",
            "visual_conflict": "comparison",
            "title_thumb_relationship": "complementary",
            "overlap_score": 0.5,
        },
        {
            "face_present": True,
            "logo_present": True,
            "numbers_present": False,
            "currency_present": False,
            "text_word_count": 6,
            "text_density": "heavy",
            "primary_archetype": "before_after",
            "layout": "collage",
            "primary_emotion": "shock",
            "visual_conflict": "none",
            "title_thumb_relationship": "amplification",
            "overlap_score": 0.25,
        },
    ]
    out = summarize_thumb_cohort(rows)
    assert out["n"] == 2
    assert out["face_rate"] == 1.0
    assert out["logo_rate"] == 0.5
    assert out["number_rate"] == 0.5
    assert out["conflict_rate"] == 0.5
    assert out["top_archetype"] == "before_after"
    assert out["top_archetype_share"] == 1.0
    assert out["top_emotion"] == "shock"
    assert out["median_text_words"] == 5.0
    assert out["median_overlap"] == 0.375
