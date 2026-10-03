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


def test_relevance_accepts_business_story():
    score = relevance_score(
        "Why packed restaurants still struggle to make money",
        "Margins, labor costs, and rent economics",
    )
    assert score >= 45
    assert is_relevant("Company announces $70B AI infrastructure investment")


def test_relevance_rejects_celebrity_gossip():
    assert not is_relevant("Celebrity dating gossip and fashion week drama")
    assert relevance_score("NBA finals celebrity gossip") < 45


def test_normalize_url_strips_trailing_slash():
    assert normalize_url("https://Example.com/Path/") == "https://example.com/Path"
    assert normalize_url("https://example.com/Path") == "https://example.com/Path"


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


def test_usable_seed_rejects_eli5():
    from app.discovery.seeds import _is_usable_seed

    assert not _is_usable_seed("explain it to me like I'm 4")
    assert _is_usable_seed("company earnings business model")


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
