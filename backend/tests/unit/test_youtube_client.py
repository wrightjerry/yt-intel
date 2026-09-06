from __future__ import annotations

import httpx

from app.services.youtube.client import YouTubeClient


def test_channels_list_records_quota_and_returns_json():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "key=test-key" in str(request.url)
        return httpx.Response(
            200,
            json={"items": [{"id": "UCabcabcabcabcabcabcabca", "snippet": {"title": "X"}}]},
        )

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport)
    client = YouTubeClient(api_key="test-key", client=http)
    data = client.channels_list(part="snippet", id="UCabcabcabcabcabcabcabca")
    assert data["items"][0]["id"].startswith("UC")
    assert client.calls[-1]["quota_units"] == 1
    assert client.calls[-1]["ok"] is True
    client.close()
