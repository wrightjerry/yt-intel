"""Smoke test for long-form script pipeline with mocked LLM."""

from __future__ import annotations

import json
from typing import Any

from app.config import Settings
from app.production.script_passes.architect import run_architect
from app.production.script_passes.beats import run_beat_sheet
from app.production.script_passes.helpers import narration_word_count


class FakeCompleter:
    def __init__(self, responses: list[dict[str, Any]]):
        self.responses = list(responses)
        self.calls = 0

    def complete_json(self, *, system: str, user: str, model: str) -> tuple[str, dict[str, int]]:
        self.calls += 1
        if not self.responses:
            raise RuntimeError("no fake responses left")
        payload = self.responses.pop(0)
        return json.dumps(payload), {"input_tokens": 1, "output_tokens": 1}


def _settings() -> Settings:
    return Settings(
        openai_api_key="test",
        openai_production_model="gpt-test",
        script_default_target_minutes=15,
        script_duration_min_minutes=11,
        script_duration_max_minutes=20,
        narrator_wpm=145,
    )


def test_architect_clamps_duration():
    client = FakeCompleter(
        [
            {
                "central_question": "Why?",
                "viewer_promise": "p",
                "core_thesis": "t",
                "initial_assumption": "a",
                "central_contradiction": "c",
                "why_it_matters": "m",
                "financial_stakes": "f",
                "human_stakes": "h",
                "key_reveal_1": "r1",
                "key_reveal_2": "r2",
                "key_reveal_3": "r3",
                "additional_reveals": [],
                "economic_mechanism": "e",
                "human_story": "s",
                "counterargument_or_complication": "x",
                "ending_payoff": "p",
                "recommended_duration_minutes": 99,
                "duration_rationale": "too long",
                "chapter_outline": [{"id": "ch1", "title": "One", "purpose": "setup"}],
            }
        ]
    )
    out = run_architect(
        client=client,
        settings=_settings(),
        project_title="Test",
        original_angle=None,
        creative_brief={},
        story_architecture_8a={},
        competitor_analysis=None,
        claims=[{"id": "c1", "claim_text": "fact", "status": "verified"}],
    )
    assert out["recommended_duration_minutes"] == 20.0


def test_beat_sheet_produces_budgeted_beats():
    sheet_beats = []
    for i in range(12):
        sheet_beats.append(
            {
                "beat_id": f"b{i+1}",
                "chapter_id": "ch1" if i < 6 else "ch2",
                "chapter_title": "A" if i < 6 else "B",
                "purpose": f"p{i}",
                "estimated_seconds": 100,
                "viewer_question": "q",
                "information_delivered": "i",
                "claim_ids": ["c1"],
                "story_function": "EVIDENCE",
            }
        )
    client = FakeCompleter(
        [
            {
                "beats": sheet_beats,
                "chapters": [
                    {"id": "ch1", "title": "A", "purpose": "setup"},
                    {"id": "ch2", "title": "B", "purpose": "payoff"},
                ],
                "total_estimated_seconds": 1200,
            }
        ]
    )
    architect = {"recommended_duration_minutes": 20, "chapter_outline": []}
    out = run_beat_sheet(
        client=client,
        settings=_settings(),
        architect=architect,
        claims=[{"id": "c1", "claim_text": "fact", "status": "verified"}],
        project_title="Test",
    )
    assert len(out["beats"]) == 12
    # 12*100=1200 vs budget 1200 — within 25%, no rescale required
    assert out["total_estimated_seconds"] == 1200


def test_narration_word_count():
    beats = [{"narration": "One two three"}, {"narration": "four five"}]
    assert narration_word_count(beats) == 5
