"""Smoke tests for topic-agnostic editorial revise pass."""

from __future__ import annotations

from app.config import Settings
from app.production.script_passes.editorial_revise import run_editorial_revise


class FakeCompleter:
    def __init__(self, payload: dict):
        self.payload = payload
        self.last_user = ""

    def complete_json(self, *, system: str, user: str, model: str):
        self.last_user = user
        self.last_system = system
        import json

        return json.dumps(self.payload), {"prompt_tokens": 1, "completion_tokens": 1}


def test_editorial_revise_requires_notes():
    client = FakeCompleter({"beats": []})
    settings = Settings(
        openai_api_key="x",
        openai_production_model="gpt-test",
    )
    try:
        run_editorial_revise(
            client=client,
            settings=settings,
            project_title="Any Topic",
            revision_notes="  hi  ",
            beats=[{"id": "b1", "narration": "Hello world.", "claim_ids": []}],
            claims=[{"id": "c1", "claim_text": "A fact", "status": "verified"}],
        )
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "too short" in str(exc).lower()


def test_editorial_revise_is_topic_agnostic_and_returns_beats():
    client = FakeCompleter(
        {
            "beats": [
                {
                    "id": "b1",
                    "chapter_id": "ch1",
                    "chapter_title": "Intro",
                    "narration": "Revised narration grounded in the claim.",
                    "approx_seconds": 20,
                    "claim_ids": ["c1"],
                    "beat_role": "hook",
                }
            ],
            "change_log": [
                {
                    "beat_id": "b1",
                    "action": "rewrote",
                    "old_summary": "vague",
                    "new_summary": "claim-linked",
                    "reason": "notes asked for precision",
                }
            ],
            "removed_beat_ids": [],
            "human_story_report": [],
            "notes_applied_summary": "Tightened hook",
            "unresolved_requests": [],
        }
    )
    settings = Settings(
        openai_api_key="x",
        openai_production_model="gpt-test",
    )
    out = run_editorial_revise(
        client=client,
        settings=settings,
        project_title="Widget Markets Explained",
        revision_notes="Fix the opening statistic using only provided claims. Do not invent people.",
        beats=[
            {
                "id": "b1",
                "chapter_id": "ch1",
                "chapter_title": "Intro",
                "narration": "Vague opening.",
                "approx_seconds": 18,
                "claim_ids": [],
                "beat_role": "hook",
            }
        ],
        claims=[{"id": "c1", "claim_text": "Widget prices rose 3% in 2026.", "status": "verified"}],
    )
    assert len(out["beats"]) == 1
    assert out["beats"][0]["claim_ids"] == ["c1"]
    assert "Widget Markets" in client.last_user
    assert "credit card" not in client.last_system.lower()
    assert "Do NOT invent facts" in client.last_system
