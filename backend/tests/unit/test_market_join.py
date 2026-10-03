"""Unit tests for Phase 6A market join helpers."""

from app.market.constants import COHORT_VALUES, TAXONOMY_VERSION
from app.market.join import build_overview


class _EmptyDB:
    def query(self, *args, **kwargs):
        return self

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def all(self):
        return []


def test_taxonomy_constant():
    assert TAXONOMY_VERSION == "cross_channel_taxonomy_v1"
    assert "market_leader" in COHORT_VALUES
    assert "emerging_challenger" in COHORT_VALUES
    assert "control" in COHORT_VALUES


def test_empty_workspace_overview_zeros():
    out = build_overview(_EmptyDB(), "ws-empty")
    assert out["channels_total"] == 0
    assert out["channels_with_structure"] == 0
    assert out["channels_with_thumb_analysis"] == 0
    assert out["longform_videos"] == 0
    assert out["longform_with_perf"] == 0
    assert out["recent_90d"] == 0
    assert out["recent_breakouts"] == 0
    assert out["taxonomy_version"] == TAXONOMY_VERSION
    assert out["calculation_version"]
