from io import BytesIO

from PIL import Image

from app.thumbnails.acquire import cdn_fallback_urls, image_hash, parse_image_meta


def test_image_hash_stable():
    assert image_hash(b"abc") == image_hash(b"abc")
    assert image_hash(b"abc") != image_hash(b"abd")


def test_cdn_fallback_includes_primary_first_and_ladder():
    urls = cdn_fallback_urls("dQw4w9WgXcQ", "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg")
    assert urls[0].endswith("maxresdefault.jpg")
    assert any("hqdefault.jpg" in u for u in urls)
    assert len(urls) == len(set(urls))
    assert len(urls) <= 3


def test_cdn_fallback_without_primary_still_has_ladder():
    urls = cdn_fallback_urls("abcdefghijk", None)
    assert urls[0].endswith("hqdefault.jpg")
    assert len(urls) >= 1
    assert len(urls) <= 3


def test_parse_image_meta_jpeg():
    buf = BytesIO()
    Image.new("RGB", (2, 3), (10, 20, 30)).save(buf, format="JPEG")
    w, h, fmt = parse_image_meta(buf.getvalue())
    assert w == 2 and h == 3
    assert fmt == "jpeg"
