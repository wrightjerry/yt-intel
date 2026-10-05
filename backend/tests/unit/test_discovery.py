"""Unit tests for discovery relevance + dedupe."""

from app.discovery.dataforseo import (
    _news_items_from_response,
    _search_volume_from_response,
    _trends_from_response,
    dataforseo_configured,
)
from app.discovery.dedupe import cluster_items, content_hash, normalize_url, should_merge
from app.discovery.relevance import is_relevant, relevance_score
from app.config import Settings


def test_relevance_requires_seed_query():
    # No hardcoded niche lexicon — without a seed query, score is 0
    assert relevance_score("Why packed restaurants still struggle to make money") == 0
    assert not is_relevant("Company announces $70B AI infrastructure investment")


def test_relevance_seed_mismatch_is_weak():
    # Title unrelated to the Market seed should not clear the accept threshold
    assert not is_relevant(
        "Celebrity dating gossip and fashion week drama",
        query="best protein for muscle gain",
    )
    assert (
        relevance_score("NBA finals celebrity gossip", query="car rental business") < 45
    )


def test_relevance_seed_query_accepts_non_finance_niche():
    score = relevance_score(
        "Best protein powder for muscle gain in 2026",
        "Whey vs casein for athletes",
        query="best protein for muscle gain",
    )
    assert score >= 45
    assert is_relevant(
        "Best protein powder for muscle gain in 2026",
        query="best protein for muscle gain",
    )


def test_normalize_url_strips_trailing_slash():
    assert normalize_url("https://Example.com/Path/") == "https://example.com/Path"
    assert normalize_url("https://example.com/Path") == "https://example.com/Path"


def test_normalize_url_keeps_youtube_video_id():
    a = normalize_url("https://www.youtube.com/watch?v=ebWL2TrIssA")
    b = normalize_url("https://www.youtube.com/watch?v=tmryHfunyQ4")
    assert a == "https://www.youtube.com/watch?v=ebWL2TrIssA"
    assert b == "https://www.youtube.com/watch?v=tmryHfunyQ4"
    assert a != b
    # Same video with trailing junk still collapses to same identity
    assert normalize_url("https://www.YouTube.com/watch?v=ebWL2TrIssA&t=10s") == (
        "https://www.youtube.com/watch?v=ebWL2TrIssA&t=10s"
    )


def test_should_merge_same_url():
    assert should_merge(
        url_a="https://news.example/a",
        url_b="https://news.example/a/",
        title_a="One",
        title_b="Two totally different",
        hash_a="x",
        hash_b="y",
    )


def test_should_merge_similar_titles():
    assert should_merge(
        url_a="https://a.example/1",
        url_b="https://b.example/2",
        title_a="Company announces $70B AI infrastructure investment",
        title_b="Company announces $70 billion AI infrastructure investment plan",
        hash_a=content_hash("a", "https://a.example/1"),
        hash_b=content_hash("b", "https://b.example/2"),
    )


def test_cluster_collapses_duplicate_news():
    items = [
        {
            "source_kind": "dataforseo",
            "provider": "dataforseo",
            "title": "Acme announces $70B AI spend",
            "url": "https://a.example/1",
            "relevance_score": 80,
            "content_hash": content_hash("Acme announces $70B AI spend", "https://a.example/1"),
            "summary": "Capex",
        },
        {
            "source_kind": "dataforseo",
            "provider": "dataforseo",
            "title": "Acme announces $70 billion AI spend",
            "url": "https://b.example/2",
            "relevance_score": 75,
            "content_hash": content_hash("Acme announces $70 billion AI spend", "https://b.example/2"),
            "summary": "Same story",
        },
        {
            "source_kind": "external_youtube",
            "provider": "youtube",
            "title": "Totally unrelated restaurant margin paradox explained",
            "url": "https://youtube.com/watch?v=abc",
            "relevance_score": 70,
            "content_hash": content_hash(
                "Totally unrelated restaurant margin paradox explained",
                "https://youtube.com/watch?v=abc",
            ),
        },
    ]
    clusters = cluster_items(items)
    assert len(clusters) == 2
    mixed = [c for c in clusters if "Acme" in c["title"]][0]
    assert mixed["metadata_json"]["source_count"] == 2


def test_include_dataforseo_defaults_off():
    from app.discovery.pipeline import include_dataforseo_enabled

    assert include_dataforseo_enabled(None) is False
    assert include_dataforseo_enabled({}) is False
    assert include_dataforseo_enabled({"stage": "queued"}) is False
    assert include_dataforseo_enabled({"include_dataforseo": False}) is False
    assert include_dataforseo_enabled({"include_dataforseo": True}) is True


def test_supersede_stale_keeps_this_run_and_rejected():
    """Replace-on-run: active rows not in keep_keys become superseded; rejected stay."""
    from datetime import datetime, timezone
    from uuid import uuid4

    from app.discovery.constants import STATUS_ACTIVE, STATUS_REJECTED, STATUS_SUPERSEDED
    from app.discovery.pipeline import supersede_stale_discovery_candidates
    from app.models import DiscoveryCandidate, Workspace

    from app.db.session import get_session_factory

    Session = get_session_factory()
    db = Session()
    w = Workspace(id=str(uuid4()), name="Disc Replace")
    db.add(w)
    db.flush()
    now = datetime.now(timezone.utc)
    keep = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="keep-me",
        source_kind="external_youtube",
        title="Keep",
        content_type="timely",
        evidence_json=[],
        metadata_json={},
        discovered_at=now,
        status=STATUS_ACTIVE,
    )
    stale = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="stale-me",
        source_kind="dataforseo",
        title="Stale",
        content_type="timely",
        evidence_json=[],
        metadata_json={},
        discovered_at=now,
        status=STATUS_ACTIVE,
    )
    rejected = DiscoveryCandidate(
        id=str(uuid4()),
        workspace_id=w.id,
        canonical_key="rejected-me",
        source_kind="dataforseo",
        title="Rejected",
        content_type="timely",
        evidence_json=[],
        metadata_json={},
        discovered_at=now,
        status=STATUS_REJECTED,
    )
    db.add_all([keep, stale, rejected])
    db.commit()
    try:
        n = supersede_stale_discovery_candidates(db, w.id, keep_keys={"keep-me"})
        db.commit()
        assert n == 1
        db.refresh(keep)
        db.refresh(stale)
        db.refresh(rejected)
        assert keep.status == STATUS_ACTIVE
        assert stale.status == STATUS_SUPERSEDED
        assert rejected.status == STATUS_REJECTED
    finally:
        db.query(DiscoveryCandidate).filter(DiscoveryCandidate.workspace_id == w.id).delete(
            synchronize_session=False
        )
        db.delete(w)
        db.commit()
        db.close()


def test_dataforseo_unavailable_without_credentials():
    s = Settings(dataforseo_login="", dataforseo_password="")
    assert dataforseo_configured(s) is False


def test_dataforseo_news_normalization():
    payload = {
        "tasks": [
            {
                "status_code": 20000,
                "result": [
                    {
                        "items": [
                            {
                                "title": "Fed signals rate path",
                                "url": "https://news.example/fed",
                                "domain": "news.example",
                                "source": "Example News",
                                "timestamp": "2026-09-20T12:00:00+00:00",
                                "description": "Interest rates and inflation",
                            }
                        ]
                    }
                ],
            }
        ]
    }
    items = _news_items_from_response(payload)
    assert len(items) == 1
    assert items[0]["title"] == "Fed signals rate path"
    assert items[0]["url"] == "https://news.example/fed"


def test_sanitize_ads_keyword_limits():
    from app.discovery.dataforseo import _sanitize_ads_keyword

    assert _sanitize_ads_keyword("Business Economics!!!") == "business economics"
    assert _sanitize_ads_keyword("explain it to me like I'm 4") == "explain it to me like i m 4"
    long = " ".join(["word"] * 15)
    cleaned = _sanitize_ads_keyword(long)
    assert cleaned is not None
    assert len(cleaned.split()) <= 10


def test_usable_seed_rejects_eli5_accepts_any_niche():
    from app.discovery.seeds import _is_usable_seed

    assert not _is_usable_seed("explain it to me like I'm 4")
    assert _is_usable_seed("company earnings business model")
    # Must accept non-finance Market themes (no business-lexicon gate on seeds)
    assert _is_usable_seed("best protein for muscle gain")
    assert _is_usable_seed("home gym equipment costs")


def test_build_seed_queries_market_only_no_hardcoded_defaults(monkeypatch):
    from app.discovery import seeds as seeds_mod

    monkeypatch.setattr(
        seeds_mod,
        "build_demand_themes",
        lambda db, workspace_id: {
            "themes": [
                {
                    "title": "best protein for muscle gain",
                    "channel_count": 3,
                    "comment_count_sum": 120,
                },
                {
                    "title": "home gym equipment costs",
                    "channel_count": 2,
                    "comment_count_sum": 80,
                },
                {
                    "title": "explain it to me like I'm 5",
                    "channel_count": 5,
                    "comment_count_sum": 200,
                },
                {
                    "title": "business economics explained",
                    "channel_count": 1,
                    "comment_count_sum": 10,
                },
            ]
        },
    )
    out = seeds_mod.build_seed_queries(object(), "ws", limit=8)
    assert out == [
        "best protein for muscle gain",
        "home gym equipment costs",
        "business economics explained",
    ]
    assert "company earnings business model" not in out
    assert "corporate strategy money" not in out


def test_build_seed_queries_empty_when_no_usable_themes(monkeypatch):
    from app.discovery import seeds as seeds_mod

    monkeypatch.setattr(
        seeds_mod,
        "build_demand_themes",
        lambda db, workspace_id: {"themes": []},
    )
    assert seeds_mod.build_seed_queries(object(), "ws") == []


def test_dataforseo_trends_and_volume_parsers():
    trends = _trends_from_response(
        {
            "tasks": [
                {
                    "result": [
                        {
                            "items": [
                                {
                                    "type": "google_trends_graph",
                                    "data": [
                                        {"values": [10]},
                                        {"values": [12]},
                                        {"values": [40]},
                                        {"values": [50]},
                                        {"values": [60]},
                                        {"values": [70]},
                                    ],
                                },
                                {
                                    "type": "google_trends_queries_list",
                                    "data": {"rising": [{"query": "ai capex"}], "top": []},
                                },
                            ]
                        }
                    ]
                }
            ]
        },
        keywords=["ai infrastructure"],
    )
    assert trends["rising"] is True
    assert "ai capex" in trends["related_queries"]

    volumes = _search_volume_from_response(
        {
            "tasks": [
                {
                    "result": [
                        {"keyword": "earnings", "search_volume": 12000, "competition": 0.4, "cpc": 1.2}
                    ]
                }
            ]
        }
    )
    assert volumes[0]["keyword"] == "earnings"
    assert volumes[0]["search_volume"] == 12000
