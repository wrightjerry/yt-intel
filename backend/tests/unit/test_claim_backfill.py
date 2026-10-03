"""Unit tests for targeted claim backfill helpers."""

from app.production.claim_backfill import BACKFILL_STAGE_LABELS, _evidence_supports_key_figures
from app.production.constants import CLAIM_REJECTED, CLAIM_INACTIVE_STATUSES


def test_backfill_stage_labels_cover_pipeline():
    for stage in ("queued", "parse", "sources", "extract", "persist", "done", "failed"):
        assert stage in BACKFILL_STAGE_LABELS
        assert BACKFILL_STAGE_LABELS[stage]


def test_rejected_is_inactive_not_script_usable_status():
    assert CLAIM_REJECTED in CLAIM_INACTIVE_STATUSES


def test_evidence_requires_key_figures_in_excerpts():
    claim = "Researchers estimated a $15.1 billion cross-subsidy."
    assert (
        _evidence_supports_key_figures(
            claim,
            [{"excerpt": "We estimate a $15.1 billion annual transfer via rewards."}],
        )
        is True
    )
    assert (
        _evidence_supports_key_figures(
            claim,
            [{"excerpt": "Rewards expenses totaled $34.8 billion."}],
        )
        is False
    )
    assert _evidence_supports_key_figures("Banks issue cards.", [{"excerpt": "Banks issue cards."}]) is True
