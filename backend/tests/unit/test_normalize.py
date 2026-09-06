"""Normalize YouTube JSON → typed records (no API, no DB)."""

from app.services.youtube.normalize import normalize_channel, normalize_video, parse_int


def test_hidden_subscriber_count_is_null_not_zero():
    item = {
        "id": "UCabcabcabcabcabcabcabca",
        "snippet": {"title": "Test", "publishedAt": "2020-01-01T00:00:00Z"},
        "statistics": {"hiddenSubscriberCount": True, "videoCount": "10", "viewCount": "100"},
        "contentDetails": {"relatedPlaylists": {"uploads": "UUabc"}},
    }
    data = normalize_channel(item)
    assert data["hidden_subscriber_count"] is True
    assert data["subscriber_count"] is None


def test_missing_like_count_is_null():
    item = {
        "id": "abcdefghijk",
        "snippet": {
            "title": "Why X Is Failing",
            "channelId": "UCabcabcabcabcabcabcabca",
            "publishedAt": "2024-06-01T00:00:00Z",
            "thumbnails": {"high": {"url": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg"}},
        },
        "contentDetails": {"duration": "PT12M"},
        "statistics": {"viewCount": "1000", "commentCount": "12"},
        "status": {"privacyStatus": "public", "embeddable": True},
        "topicDetails": {},
    }
    data = normalize_video(item)
    assert data["like_count"] is None
    assert data["comment_count"] == 12
    assert data["view_count"] == 1000
    assert data["duration_seconds"] == 720


def test_parse_int_rejects_negative():
    assert parse_int("-1") is None
    assert parse_int("0") == 0
