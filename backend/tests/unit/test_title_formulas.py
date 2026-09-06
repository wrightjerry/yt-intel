from app.content.title_formulas import alignment_for, classify_title


def test_every_level():
    assert classify_title("Every Level of Wealth Explained") == "every_level"
    assert classify_title("every level of banking") == "every_level"


def test_how_to_beats_question():
    assert classify_title("How to Build Passive Income") == "how_to"
    assert classify_title("Why Did This Bank Fail?") == "question"


def test_pov_i():
    assert classify_title("I Regret Buying This Stock") == "pov_i"
    assert classify_title("My $10k Mistake") == "pov_i"
    assert classify_title("POV: You Buy Your Dream Car at 25") == "pov_i"


def test_number_list():
    assert classify_title("7 Ways Banks Steal From You") == "number_list"


def test_exposed_warning():
    assert classify_title("The Dark Side of Credit Cards Exposed") == "exposed_warning"


def test_vs_contrast():
    assert classify_title("Index Funds vs Active Trading") == "vs_contrast"


def test_currency_stakes():
    assert classify_title("This Startup Hit $2B Valuation") == "currency_stakes"


def test_other():
    assert classify_title("Banking Basics") == "other"


def test_alignment_map():
    assert alignment_for("every_level", "ladder") == "aligned"
    assert alignment_for("every_level", "pov_regret") == "mismatch"
    assert alignment_for("other", "ladder") == "unknown"
    assert alignment_for("pov_i", None) == "unknown"
    assert alignment_for("how_to", "playbook") == "aligned"
    assert alignment_for("question", "myth_bust") == "aligned"
