"""Channel input parsing — no API calls. Handle or UC id only."""

import pytest

from app.services.youtube.resolver import parse_channel_input


def test_raw_channel_id():
    r = parse_channel_input("UCuAXFkgsw1L7xaCfasTcmxw")
    assert r.kind == "id"
    assert r.value == "UCuAXFkgsw1L7xaCfasTcmxw"


def test_handle_requires_at_and_strips_whitespace():
    r = parse_channel_input("  @ModernMBA  ")
    assert r.kind == "handle"
    assert r.value == "ModernMBA"


def test_handle_without_at_is_rejected():
    with pytest.raises(ValueError, match="Use @handle or a UC"):
        parse_channel_input("ModernMBA")


@pytest.mark.parametrize(
    "raw",
    [
        "https://www.youtube.com/@ModernMBA",
        "https://www.youtube.com/channel/UCuAXFkgsw1L7xaCfasTcmxw",
        "https://www.youtube.com/user/PewDiePie",
        "https://www.youtube.com/c/EconomicsExplained",
        "https://youtube.com/@HowMoneyWorks/",
        "youtube.com/@x",
    ],
)
def test_urls_are_rejected(raw: str):
    with pytest.raises(ValueError, match="Use @handle or a UC"):
        parse_channel_input(raw)
