"""Unit: external YouTube discovery skips tracked channels."""

from app.discovery.youtube import discover_external_youtube


class _FakeYT:
    def __init__(self, payload):
        self._payload = payload
        self.calls = [{"endpoint": "search.list", "quota_units": 100, "status_code": 200, "ok": True}]

    def search_list(self, **params):
        return self._payload

    def close(self):
        pass


def test_discover_external_youtube_skips_tracked(monkeypatch):
    from app.discovery import youtube as yt_mod

    monkeypatch.setattr(
        yt_mod,
        "tracked_youtube_channel_ids",
        lambda db, workspace_id: {"UCtracked"},
    )
    monkeypatch.setattr(yt_mod, "record_usage", lambda *a, **k: None)

    client = _FakeYT(
        {
            "items": [
                {
                    "id": {"videoId": "vid1"},
                    "snippet": {
                        "title": "Business economics of shipping",
                        "description": "money and logistics",
                        "channelId": "UCtracked",
                        "channelTitle": "Tracked",
                        "publishedAt": "2026-09-01T00:00:00Z",
                    },
                },
                {
                    "id": {"videoId": "vid2"},
                    "snippet": {
                        "title": "Business economics of shipping outside",
                        "description": "money and logistics",
                        "channelId": "UCother",
                        "channelTitle": "Other",
                        "publishedAt": "2026-09-01T00:00:00Z",
                    },
                },
            ]
        }
    )
    rows = discover_external_youtube(
        db=None,  # type: ignore[arg-type]
        workspace_id="ws",
        queries=["business economics"],
        client=client,  # type: ignore[arg-type]
    )
    assert len(rows) == 1
    assert rows[0]["external_id"] == "vid2"
    assert rows[0]["channel_id"] == "UCother"
    assert rows[0]["source_kind"] == "external_youtube"
