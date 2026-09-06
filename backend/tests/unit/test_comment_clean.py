from app.comments.clean import normalize_comment_text


def test_collapses_whitespace_without_rewriting_the_request():
    raw = "bro please do   private equity buying\n\n\nvet clinics"
    out = normalize_comment_text(raw)
    assert out == "bro please do private equity buying\n\nvet clinics"


def test_preserves_emoji_and_numbers():
    raw = "Do $4.3B 🔥 next"
    assert normalize_comment_text(raw) == "Do $4.3B 🔥 next"


def test_empty_stays_empty():
    assert normalize_comment_text("") == ""
    assert normalize_comment_text("   ") == ""
