from app.content.titles_board import summarize_titles_cohort


def test_summarize_empty():
    out = summarize_titles_cohort([])
    assert out["n"] == 0
    assert out["top_formula"] is None
    assert out["alignment_rate"] is None
    assert out["mismatch_n"] == 0
    assert out["videos"] == []


def test_summarize_formulas_and_alignment():
    rows = [
        {
            "id": "a",
            "title": "Every Level of A",
            "relative_performance": 3.0,
            "performance_bucket": "breakout",
            "formula": "every_level",
            "alignment": "aligned",
            "archetype": "ladder",
            "title_word_count": 4,
            "has_question": False,
        },
        {
            "id": "b",
            "title": "Every Level of B",
            "relative_performance": 2.0,
            "performance_bucket": "strong",
            "formula": "every_level",
            "alignment": "aligned",
            "archetype": "ladder",
            "title_word_count": 4,
            "has_question": False,
        },
        {
            "id": "c",
            "title": "Why Banks Fail?",
            "relative_performance": 1.1,
            "performance_bucket": "breakout",
            "formula": "question",
            "alignment": "mismatch",
            "archetype": "ladder",
            "title_word_count": 3,
            "has_question": True,
        },
    ]
    out = summarize_titles_cohort(rows)
    assert out["n"] == 3
    assert out["top_formula"] == "every_level"
    assert out["top_formula_share"] == 2 / 3
    assert out["alignment_rate"] == 2 / 3
    assert out["mismatch_n"] == 1
    assert out["question_rate"] == 1 / 3
    assert out["median_title_words"] == 4.0
