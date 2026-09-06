"""Title heuristic tests — derived flags, not YouTube metrics."""

from app.metrics.titles import analyze_title


def test_length_and_word_count():
    f = analyze_title("Why Boeing Is Failing")
    assert f.title_length == len("Why Boeing Is Failing")
    assert f.title_word_count == 4


def test_contains_number_and_currency():
    f = analyze_title("The $47 Billion Business Behind Funerals")
    assert f.title_contains_number is True
    assert f.title_contains_currency is True
    assert f.title_contains_question is False


def test_question_mark_and_leading_why():
    f = analyze_title("Why Can't Tesla Survive?")
    assert f.title_contains_question is True


def test_negative_and_positive_lexicon():
    neg = analyze_title("The Collapse of WeWork")
    assert neg.title_contains_negative_language is True
    pos = analyze_title("How Costco Became Unstoppable")
    assert pos.title_contains_positive_language is True


def test_empty_title():
    f = analyze_title("")
    assert f.title_length == 0
    assert f.title_word_count == 0
    assert f.title_contains_number is False
