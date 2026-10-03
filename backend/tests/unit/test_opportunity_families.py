"""Unit tests for Phase 7C family collapse."""

from app.opportunity.families import assign_families


def test_assign_families_merges_similar_titles():
    cands = [
        {
            "canonical_key": "a",
            "title": "investing for beginners guide",
            "primary_source_kind": "demand_theme",
            "opportunity_score": 80.0,
            "confidence_score": 70.0,
        },
        {
            "canonical_key": "b",
            "title": "investing for beginners",
            "primary_source_kind": "demand_theme",
            "opportunity_score": 70.0,
            "confidence_score": 60.0,
        },
        {
            "canonical_key": "c",
            "title": "completely unrelated yacht tax",
            "primary_source_kind": "demand_theme",
            "opportunity_score": 50.0,
            "confidence_score": 50.0,
        },
    ]
    out = assign_families(cands)
    fam_a = next(x for x in out if x["canonical_key"] == "a")
    fam_b = next(x for x in out if x["canonical_key"] == "b")
    fam_c = next(x for x in out if x["canonical_key"] == "c")
    assert fam_a["family_id"] == fam_b["family_id"]
    assert fam_a["family_size"] == 2
    assert fam_a["is_family_primary"] is True
    assert fam_b["is_family_primary"] is False
    assert fam_c["family_size"] == 1
    assert fam_c["family_id"] != fam_a["family_id"]


def test_assign_families_singleton():
    out = assign_families(
        [
            {
                "canonical_key": "x",
                "title": "solo",
                "primary_source_kind": "demand_theme",
                "opportunity_score": 10.0,
                "confidence_score": 10.0,
            }
        ]
    )
    assert out[0]["family_size"] == 1
    assert out[0]["is_family_primary"] is True
