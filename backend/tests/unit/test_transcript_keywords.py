from app.transcripts.normalize import extract_categories, extract_keywords


def test_extracts_apify_tags_as_keywords():
    item = {
        "tags": ["Story of YouTube", "youtube documentary", "youtube"],
        "categories": ["Education"],
    }
    assert extract_keywords(item) == [
        "Story of YouTube",
        "youtube documentary",
        "youtube",
    ]
    assert extract_categories(item) == ["Education"]


def test_missing_tags_stay_none():
    assert extract_keywords({"success": True}) is None
    assert extract_categories({}) is None


def test_empty_list_is_none():
    assert extract_keywords({"tags": []}) is None


def test_keywords_alias_if_actor_uses_that_key():
    assert extract_keywords({"keywords": ["foo", "bar"]}) == ["foo", "bar"]
