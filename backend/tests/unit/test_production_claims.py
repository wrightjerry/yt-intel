"""Unit tests for Phase 8A claim normalization + OpenAI client."""

import pytest

from app.config import Settings
from app.production.claims import normalize_claim
from app.production.openai_client import OpenAIClient, OpenAIError


def test_normalize_claim_requires_valid_source_for_script_usable():
    known = {"src-1"}
    raw = {
        "claim_text": "Revenue grew 20%.",
        "status": "verified",
        "script_usable": True,
        "evidence": [{"source_id": "src-1", "excerpt": "grew 20%"}],
    }
    out = normalize_claim(raw, known_source_ids=known)
    assert out is not None
    assert out["script_usable"] is True
    assert out["status"] == "verified"


def test_normalize_claim_blocks_script_usable_without_evidence():
    raw = {
        "claim_text": "Invented fact",
        "status": "verified",
        "script_usable": True,
        "evidence": [],
    }
    out = normalize_claim(raw, known_source_ids=set())
    assert out is not None
    assert out["script_usable"] is False


def test_normalize_claim_blocks_unknown_source_ids():
    raw = {
        "claim_text": "Something",
        "status": "supported_inference",
        "script_usable": True,
        "evidence": [{"source_id": "missing", "excerpt": "x"}],
    }
    out = normalize_claim(raw, known_source_ids={"real"})
    assert out is not None
    assert out["evidence_json"] == []
    assert out["script_usable"] is False


def test_normalize_claim_disputed_not_script_usable():
    known = {"src-1"}
    raw = {
        "claim_text": "Disputed claim",
        "status": "disputed",
        "script_usable": True,
        "evidence": [{"source_id": "src-1", "excerpt": "maybe"}],
    }
    out = normalize_claim(raw, known_source_ids=known)
    assert out is not None
    assert out["script_usable"] is False


def test_openai_client_missing_key_raises():
    client = OpenAIClient(api_key="", settings=Settings(openai_api_key=""))
    with pytest.raises(OpenAIError, match="OPENAI_API_KEY"):
        client.complete_json(system="s", user="u", model="gpt-4.1")
    client.close()
