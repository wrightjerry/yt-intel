from app.content.structure import (
    SECTION_ROLES,
    normalize_structure,
    parse_structure_response,
)


def test_normalize_maps_bad_role_to_other():
    raw = {
        "archetype": "ladder",
        "archetype_rationale": "levels of wealth",
        "sections": [
            {
                "role": "prologue",
                "start_seconds": 0,
                "end_seconds": 20,
                "function_text": "open",
                "devices": ["contradiction", "nope"],
                "evidence_quote": "so here's the thing",
                "evidence_start": 0,
                "evidence_end": 5,
            }
        ],
    }
    out = normalize_structure(raw, duration_seconds=100)
    assert out["sections"][0]["role"] == "other"
    assert out["sections"][0]["devices"] == ["contradiction"]
    assert out["archetype"] == "ladder"


def test_normalize_remaps_bad_archetype_to_playbook():
    raw = {"archetype": "epic_saga", "archetype_rationale": "x", "sections": []}
    out = normalize_structure(raw, duration_seconds=60)
    assert out["archetype"] == "playbook"
    assert "remapped" in out["archetype_rationale"].lower()


def test_parse_extracts_json_fence():
    text = 'Here:\n```json\n{"archetype":"ladder","archetype_rationale":"r","sections":[]}\n```'
    assert parse_structure_response(text)["archetype"] == "ladder"


def test_section_roles_locked():
    assert "setup" not in SECTION_ROLES
    assert "hook" in SECTION_ROLES


def test_derive_timing_from_sections():
    raw = {
        "archetype": "ladder",
        "archetype_rationale": "r",
        "sections": [
            {
                "role": "hook",
                "start_seconds": 0,
                "end_seconds": 12,
                "function_text": "grab",
                "devices": ["question"],
                "evidence_quote": "why do people",
                "evidence_start": 0,
                "evidence_end": 4,
            },
            {
                "role": "conflict",
                "start_seconds": 40,
                "end_seconds": 55,
                "function_text": "tension",
                "devices": [],
                "evidence_quote": "but then",
                "evidence_start": 40,
                "evidence_end": 42,
            },
            {
                "role": "reveal",
                "start_seconds": 80,
                "end_seconds": 95,
                "function_text": "payoff",
                "devices": [],
                "evidence_quote": "the truth is",
                "evidence_start": 80,
                "evidence_end": 82,
            },
        ],
    }
    out = normalize_structure(raw, duration_seconds=100)
    timing = out["timing"]
    assert timing["first_stake_start"] == 0
    assert timing["first_stake_end"] == 12
    assert timing["conflict_peak_start"] == 40
    assert timing["reveal_start"] == 80
    assert abs(out["sections"][0]["pct_duration"] - 12.0) < 0.01
