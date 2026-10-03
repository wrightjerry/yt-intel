"""Unit: discovery → Phase 7 mapping keeps missing scores as None."""

from datetime import datetime, timezone
from uuid import uuid4

from app.models.discovery import DiscoveryCandidate
from app.opportunity.generate import _candidate_from_discovery
from app.opportunity.scoring import score_bundle


def test_missing_performance_stays_none_in_score_bundle():
    scored = score_bundle(
        demand=50.0,
        performance=None,
        supply=40.0,
        saturation=None,
        momentum=None,
        audience_gap=55.0,
        emerging=None,
        novelty=70.0,
        framework_fit=None,
        packaging_fit=None,
        evergreen=40.0,
        timeliness=80.0,
        channel_count=0,
        evidence_n=3,
        generality="insufficient_evidence",
    )
    assert scored["performance"] is None
    assert scored["opportunity_score"] is not None
    # Must not treat missing performance as zero drag beyond omitting the weight
    assert scored["opportunity_score"] > 0


def test_discovery_candidate_maps_with_unknown_performance():
    dc = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=str(uuid4()),
        canonical_key="abc123",
        source_kind="external_youtube",
        title="Where does AI infrastructure spending actually go?",
        topic="ai infrastructure spending",
        angle="Where does the money go?",
        why_now="External YouTube coverage outside tracked set",
        content_type="hybrid",
        evidence_json=[
            {
                "kind": "external_youtube",
                "url": "https://www.youtube.com/watch?v=xyz",
                "title": "AI spend explained",
            }
        ],
        relevance_score=72.0,
        novelty_score=80.0,
        status="active",
        discovered_at=datetime.now(timezone.utc),
    )
    row = _candidate_from_discovery(
        dc,
        recent_titles=["Other video about banks"],
        weight_profile="balanced",
        now=datetime.now(timezone.utc),
    )
    assert row["primary_source_kind"] == "external_youtube"
    assert row["performance_score"] is None
    assert row["opportunity_score"] is not None
    assert "discovery" in {e["kind"] for e in row["evidence"]}
