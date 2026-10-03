"""Unit tests for Phase 6C demand theme helpers."""

from app.market.demand_themes import cluster_centroid, should_merge, title_jaccard


def test_title_jaccard_overlap():
    assert title_jaccard("financial literacy schools", "financial literacy in schools") >= 0.5
    assert title_jaccard("crypto tulips", "baking bread") < 0.5


def test_should_merge_prefers_cosine():
    assert should_merge(cosine=0.9, jaccard=0.0) is True
    assert should_merge(cosine=0.5, jaccard=0.9) is False
    assert should_merge(cosine=None, jaccard=0.6) is True
    assert should_merge(cosine=None, jaccard=0.2) is False


def test_cluster_centroid_mean():
    c = cluster_centroid([[1.0, 0.0], [0.0, 1.0]])
    assert c is not None
    assert abs(float(c[0]) - 0.5) < 1e-9
    assert abs(float(c[1]) - 0.5) < 1e-9
    assert cluster_centroid([]) is None
