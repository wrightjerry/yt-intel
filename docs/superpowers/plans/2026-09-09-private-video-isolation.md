# Private Video Isolation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make videos and comments private per channel/workspace so ingest never steals another tenant’s analysis, and wipe existing shared channel data.

**Architecture:** Change uniqueness to `(channel_id, youtube_video_id)` and `(video_id, youtube_comment_id)`; fix upserts to scope lookups; Alembic migration purges all channels then applies constraints.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Postgres, pytest

## Global Constraints

- Private copies only — no shared YouTube video cache
- Hard wipe all channels for all workspaces (including Legacy); keep workspaces/memberships
- Cross-tenant access remains 404 via existing ownership helpers
- Follow existing `purge_channel` delete order (no ON DELETE CASCADE)

---

### Task 1: Failing isolation tests

**Files:**
- Modify: `backend/tests/integration/test_workspace_isolation.py`
- Test: same file

**Interfaces:**
- Consumes: `upsert_channel`, `upsert_video`, `get_settings`, `Workspace`, `Video`, `Comment`
- Produces: failing tests proving global uniqueness / reparent behavior must change

- [ ] **Step 1: Add tests for private video copies and comment scope**

Append to `backend/tests/integration/test_workspace_isolation.py`:

```python
from datetime import datetime, timezone

from app.config import get_settings
from app.ingestion.persist import upsert_channel, upsert_video
from app.models import Comment, Video
from app.comments.pipeline import _upsert_comment


@pytest.mark.integration
def test_same_youtube_video_two_workspaces_private_copies(db_session):
    settings = get_settings()
    collected = datetime.now(timezone.utc)
    a = _ws(db_session, "A")
    b = _ws(db_session, "B")
    yt_ch = "UCprivvid000000001"
    yt_vid = "vidPRIV000001"
    ca = upsert_channel(
        db_session,
        {
            "youtube_channel_id": yt_ch,
            "title": "A",
            "subscriber_count": 1,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 1,
        },
        collected_at=collected,
        workspace_id=a.id,
    )
    cb = upsert_channel(
        db_session,
        {
            "youtube_channel_id": yt_ch,
            "title": "B",
            "subscriber_count": 1,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 1,
        },
        collected_at=collected,
        workspace_id=b.id,
    )
    va = upsert_video(
        db_session,
        ca,
        {
            "youtube_video_id": yt_vid,
            "title": "Same YT id",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 100,
            "like_count": 1,
            "comment_count": 0,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    vb = upsert_video(
        db_session,
        cb,
        {
            "youtube_video_id": yt_vid,
            "title": "Same YT id B",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 200,
            "like_count": 2,
            "comment_count": 0,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    db_session.flush()
    assert va.id != vb.id
    assert va.channel_id == ca.id
    assert vb.channel_id == cb.id
    assert (
        db_session.query(Video).filter_by(youtube_video_id=yt_vid).count() == 2
    )
    # Re-upsert B must not steal A's row
    upsert_video(
        db_session,
        cb,
        {
            "youtube_video_id": yt_vid,
            "title": "B again",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 201,
            "like_count": 2,
            "comment_count": 0,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    db_session.flush()
    db_session.refresh(va)
    assert va.channel_id == ca.id
    assert va.title == "Same YT id"


@pytest.mark.integration
def test_same_youtube_comment_two_private_videos(db_session):
    settings = get_settings()
    collected = datetime.now(timezone.utc)
    a = _ws(db_session, "A")
    b = _ws(db_session, "B")
    yt_ch = "UCprivcmt000000001"
    yt_vid = "vidPRIVCMT0001"
    yt_cmt = "UgPrivComment001"
    ca = upsert_channel(
        db_session,
        {
            "youtube_channel_id": yt_ch,
            "title": "A",
            "subscriber_count": 1,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 1,
        },
        collected_at=collected,
        workspace_id=a.id,
    )
    cb = upsert_channel(
        db_session,
        {
            "youtube_channel_id": yt_ch,
            "title": "B",
            "subscriber_count": 1,
            "hidden_subscriber_count": False,
            "video_count": 1,
            "view_count": 1,
        },
        collected_at=collected,
        workspace_id=b.id,
    )
    va = upsert_video(
        db_session,
        ca,
        {
            "youtube_video_id": yt_vid,
            "title": "A vid",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 100,
            "like_count": 1,
            "comment_count": 1,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    vb = upsert_video(
        db_session,
        cb,
        {
            "youtube_video_id": yt_vid,
            "title": "B vid",
            "published_at": collected,
            "duration_seconds": 600,
            "view_count": 100,
            "like_count": 1,
            "comment_count": 1,
            "privacy_status": "public",
        },
        collected_at=collected,
        settings=settings,
    )
    db_session.flush()

    class Row:
        youtube_comment_id = yt_cmt
        parent_youtube_id = None
        author_display_name = "x"
        author_channel_id = "UCx"
        text_raw = "hello"
        like_count = 1
        published_at = collected
        updated_at = collected
        reply_count = 0
        is_reply = False
        source = "youtube"
        raw_payload = {}

    _upsert_comment(db_session, va, Row(), job_id=str(uuid4()))
    _upsert_comment(db_session, vb, Row(), job_id=str(uuid4()))
    db_session.flush()
    rows = db_session.query(Comment).filter_by(youtube_comment_id=yt_cmt).all()
    assert len(rows) == 2
    assert {c.video_id for c in rows} == {va.id, vb.id}
```

- [ ] **Step 2: Run tests — expect fail on unique constraint or stolen channel_id**

Run: `cd backend && .venv/bin/pytest tests/integration/test_workspace_isolation.py -v -m integration`

Expected: FAIL (IntegrityError and/or `va.channel_id` changed / single video row)

- [ ] **Step 3: Commit**

```bash
git add backend/tests/integration/test_workspace_isolation.py docs/superpowers/specs/2026-09-09-private-video-isolation-design.md docs/superpowers/plans/2026-09-09-private-video-isolation.md
git commit -m "test: assert private video and comment copies across workspaces"
```

---

### Task 2: Fix models + upserts

**Files:**
- Modify: `backend/app/models/video.py`
- Modify: `backend/app/models/comment.py`
- Modify: `backend/app/ingestion/persist.py` (`upsert_video`)
- Modify: `backend/app/comments/pipeline.py` (`_upsert_comment`)

**Interfaces:**
- Consumes: channel-scoped / video-scoped lookups
- Produces: upserts that never reparent across tenants

- [ ] **Step 1: Update UniqueConstraints**

In `video.py`: replace `UniqueConstraint("youtube_video_id", name="uq_videos_youtube_id")` with `UniqueConstraint("channel_id", "youtube_video_id", name="uq_videos_channel_youtube")`.

In `comment.py`: replace `UniqueConstraint("youtube_comment_id", name="uq_comments_youtube_id")` with `UniqueConstraint("video_id", "youtube_comment_id", name="uq_comments_video_youtube")`.

- [ ] **Step 2: Fix upserts**

`upsert_video`:

```python
video = (
    db.query(Video)
    .filter_by(channel_id=channel.id, youtube_video_id=data["youtube_video_id"])
    .one_or_none()
)
if video is None:
    video = Video(
        id=new_id(),
        youtube_video_id=data["youtube_video_id"],
        channel_id=channel.id,
    )
    db.add(video)
# do NOT reassign channel_id from another row
```

`_upsert_comment`:

```python
existing = (
    db.query(Comment)
    .filter_by(video_id=video.id, youtube_comment_id=row.youtube_comment_id)
    .one_or_none()
)
if existing is None:
    existing = Comment(id=new_id(), youtube_comment_id=row.youtube_comment_id, video_id=video.id)
    db.add(existing)
# do NOT reassign video_id across videos
```

- [ ] **Step 3: Commit models/upserts (tests still need DB migration for constraints)**

```bash
git add backend/app/models/video.py backend/app/models/comment.py backend/app/ingestion/persist.py backend/app/comments/pipeline.py
git commit -m "fix: scope video and comment upserts to channel/video"
```

---

### Task 3: Alembic migration — wipe + constraints

**Files:**
- Create: `backend/alembic/versions/013_private_video_isolation.py`
- Modify: `backend/scripts/supabase_schema_bootstrap.sql`
- Modify: `backend/scripts/supabase_schema_from_001.sql` (if it defines these uniques)

**Interfaces:**
- Consumes: `purge_channel` dependency order (inline SQL for all channels)
- Produces: empty channels tables + new uniques

- [ ] **Step 1: Write migration 013**

`down_revision = "012_workspace_user_id_len"`.

Upgrade:
1. `UPDATE ingestion_jobs SET status='cancelled', finished_at=NOW() WHERE status IN ('pending','running','retrying')` (or equivalent columns present).
2. Select all channel ids; for each call the same DELETE sequence as `purge_channel` (or one bulk SQL wipe mirroring that order without per-channel filter where safe).
3. Delete any remaining `ingestion_jobs` / orphan usage if needed.
4. `op.drop_constraint("uq_videos_youtube_id", "videos", type_="unique")` then create `uq_videos_channel_youtube`.
5. `op.drop_constraint("uq_comments_youtube_id", "comments", type_="unique")` then create `uq_comments_video_youtube`.

Downgrade: reverse constraints only (do not restore wiped data).

- [ ] **Step 2: Update bootstrap SQL** to match new constraints (replace old UNIQUE definitions).

- [ ] **Step 3: Run migration**

Run: `cd backend && .venv/bin/alembic upgrade head`

Expected: success; `SELECT count(*) FROM channels` → 0

- [ ] **Step 4: Run isolation tests**

Run: `cd backend && .venv/bin/pytest tests/integration/test_workspace_isolation.py -v -m integration`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/alembic/versions/013_private_video_isolation.py backend/scripts/supabase_schema_bootstrap.sql backend/scripts/supabase_schema_from_001.sql
git commit -m "fix: wipe shared channels and enforce per-channel video privacy"
```

---

### Task 4: Verify related suites

**Files:** none expected unless tests assumed global video uniqueness

- [ ] **Step 1: Run persist + comment + workspace tests**

Run: `cd backend && .venv/bin/pytest tests/integration/test_workspace_isolation.py tests/integration/test_persist_metrics.py tests/integration/test_comment_pipeline.py tests/integration/test_channel_purge.py -v -m integration`

Expected: PASS

- [ ] **Step 2: Fix any test that assumed one global `youtube_video_id` row (query by channel_id too)**

- [ ] **Step 3: Final commit if fixes needed**

---

## Spec coverage

| Spec item | Task |
|---|---|
| Video unique (channel_id, youtube_video_id) | 2, 3 |
| Comment unique (video_id, youtube_comment_id) | 2, 3 |
| Scoped upserts | 2 |
| Hard wipe all channels | 3 |
| Isolation tests | 1, 4 |
| Bootstrap SQL | 3 |
