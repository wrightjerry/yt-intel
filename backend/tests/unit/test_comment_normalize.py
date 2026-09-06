"""Public YouTube comment threads become stable rows. AI never touches the source text."""

from app.comments.normalize import comments_from_thread, normalize_comment_resource


THREAD = {
    "kind": "youtube#commentThread",
    "id": "thread1",
    "snippet": {
        "videoId": "vidABC",
        "channelId": "UCchan",
        "totalReplyCount": 1,
        "topLevelComment": {
            "id": "Ugtop",
            "snippet": {
                "authorDisplayName": "Alex",
                "authorChannelId": {"value": "UCauthor"},
                "textDisplay": "Please cover  private equity buying vet clinics",
                "textOriginal": "Please cover  private equity buying vet clinics",
                "likeCount": 42,
                "publishedAt": "2026-03-01T12:00:00Z",
                "updatedAt": "2026-03-02T12:00:00Z",
            },
        },
    },
    "replies": {
        "comments": [
            {
                "id": "Ugreply",
                "snippet": {
                    "parentId": "Ugtop",
                    "authorDisplayName": "Sam",
                    "authorChannelId": {"value": "UCsam"},
                    "textDisplay": "Yes, and hospitals too",
                    "likeCount": 3,
                    "publishedAt": "2026-03-01T13:00:00Z",
                    "updatedAt": "2026-03-01T13:00:00Z",
                },
            }
        ]
    },
}


def test_top_level_uses_public_display_text_not_rewritten():
    rows = comments_from_thread(THREAD)
    top = next(r for r in rows if not r.is_reply)
    assert top.youtube_comment_id == "Ugtop"
    assert top.video_youtube_id == "vidABC"
    assert top.author_display_name == "Alex"
    assert top.author_channel_id == "UCauthor"
    assert top.text_raw == "Please cover  private equity buying vet clinics"
    assert top.like_count == 42
    assert top.reply_count == 1
    assert top.parent_youtube_id is None
    assert top.source == "youtube.data_api.v3"


def test_reply_stays_attached_to_parent():
    rows = comments_from_thread(THREAD)
    reply = next(r for r in rows if r.is_reply)
    assert reply.youtube_comment_id == "Ugreply"
    assert reply.parent_youtube_id == "Ugtop"
    assert reply.reply_count == 0


def test_standalone_comment_resource_uses_parent_id():
    item = {
        "id": "Ugmore",
        "snippet": {
            "parentId": "Ugtop",
            "videoId": "vidABC",
            "authorDisplayName": "Pat",
            "textDisplay": "Also Dollar General",
            "likeCount": 1,
            "publishedAt": "2026-03-04T00:00:00Z",
            "updatedAt": "2026-03-04T00:00:00Z",
        },
    }
    row = normalize_comment_resource(item, video_youtube_id="vidABC")
    assert row.is_reply is True
    assert row.parent_youtube_id == "Ugtop"
    assert row.text_raw == "Also Dollar General"
