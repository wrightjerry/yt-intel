"""parse_json_object must accept Claude-style markdown fences."""

from app.production.openai_client import parse_json_object


def test_parse_plain_json():
    assert parse_json_object('{"a": 1}') == {"a": 1}


def test_parse_fenced_json():
    raw = '```json\n{"findings": [{"severity": "high"}], "summary": "ok"}\n```'
    data = parse_json_object(raw)
    assert data["summary"] == "ok"
    assert data["findings"][0]["severity"] == "high"


def test_parse_json_with_preamble():
    raw = 'Here is the result:\n{"findings": [], "summary": "clean"}\nThanks'
    data = parse_json_object(raw)
    assert data["summary"] == "clean"
