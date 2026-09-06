from app.thumbnails.extract import (
    media_type_for_format,
    normalize_extract,
    parse_extract_response,
    text_density_from_words,
)


def test_text_density_bands():
    assert text_density_from_words(0) == "none"
    assert text_density_from_words(1) == "minimal"
    assert text_density_from_words(2) == "minimal"
    assert text_density_from_words(3) == "moderate"
    assert text_density_from_words(5) == "moderate"
    assert text_density_from_words(6) == "heavy"


def test_media_type_for_format():
    assert media_type_for_format("jpeg") == "image/jpeg"
    assert media_type_for_format("JPG") == "image/jpeg"
    assert media_type_for_format("png") == "image/png"
    assert media_type_for_format("webp") == "image/webp"
    assert media_type_for_format("weird") == "image/jpeg"


def test_normalize_maps_bad_menus_and_derives_density():
    raw = {
        "visible_text": "ONE TWO THREE",
        "text_word_count": 3,
        "text_char_count": 13,
        "numbers_present": True,
        "currency_present": False,
        "percent_present": False,
        "face_present": True,
        "face_count": 1,
        "logo_present": False,
        "brand_count": 0,
        "primary_brands": ["NopeTooLong" * 5],
        "primary_subject": "spaceship",
        "secondary_subjects": ["person", "bogus", "product"],
        "layout": "not_a_layout",
        "split_screen": False,
        "visual_conflict": "comparison",
        "primary_emotion": "curiosity",
        "secondary_emotions": ["shock", "nope", "fear"],
        "primary_archetype": "face_plus_brand",
        "secondary_archetype": None,
        "title_thumb_relationship": "complementary",
        "confidence": 1.5,
        "evidence_notes": "face left, brand right",
    }
    out = normalize_extract(raw)
    assert out["primary_subject"] == "other"
    assert out["secondary_subjects"] == ["person", "product"]
    assert out["layout"] == "other"
    assert out["text_density"] == "moderate"
    assert out["secondary_emotions"] == ["shock", "fear"]
    assert out["confidence"] == 1.0
    assert len(out["primary_brands"]) <= 5
    assert all(len(b) <= 40 for b in out["primary_brands"])


def test_parse_strips_fence():
    raw = parse_extract_response('```json\n{"visible_text":"HI","text_word_count":1}\n```')
    assert raw["visible_text"] == "HI"
