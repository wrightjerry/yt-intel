from app.thumbnails.acquire import cdn_fallback_urls


def test_primary_deduped_from_ladder():
    primary = "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"
    urls = cdn_fallback_urls("abc12345678", primary)
    assert urls.count(primary) == 1
    assert urls[0] == primary
