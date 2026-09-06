# Phase 5A Thumbnail Acquire Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Thumbnails → Acquire: download original thumbnail bytes into Postgres (`BYTEA`), hash/version them, enqueue `fetch_thumbnail` jobs, and show stored images — no vision LLM.

**Architecture:** Mirror Frameworks 4A Collect pattern: eligibility → enqueue (cap 30, cohort15) → worker downloads via httpx with YouTube CDN quality fallbacks → SHA-256 hash-skip or append-only `thumbnail_assets` row (`is_current`). UI at `/thumbnails` with Inspect/Cohorts disabled.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, httpx, Pillow (dims only), Next.js, Postgres

**Spec:** `docs/superpowers/specs/2026-09-06-phase5-thumbnail-intelligence-design.md` (5A section only)

## Global Constraints

- No vision LLM in 5A; provider=`internal`; job_type=`fetch_thumbnail`
- Never overwrite `videos.thumbnail_url` or mutate AI onto `image_bytes`
- Store originals in Postgres `BYTEA` only (no local disk / S3)
- Append-only versions: new hash → new row + `is_current`; same hash → skip
- Eligibility: `long_form` + non-null `thumbnail_url` + no open fetch job
- Enqueue cap 30; Acquire 15 = 5 breakout/strong + 5 normal + 5 under
- Association ≠ CTR copy on UI if any perf columns shown

## File map

| File | Responsibility |
|---|---|
| `backend/app/thumbnails/acquire.py` | Pure helpers: `image_hash`, `cdn_fallback_urls`, `parse_image_meta`, constants, reuse `pick_cohort15` |
| `backend/app/thumbnails/pipeline.py` | Eligibility list, enqueue, fetch_one worker, coverage |
| `backend/app/models/thumbnail.py` | `ThumbnailAsset` model |
| `backend/alembic/versions/009_thumbnail_assets.py` | Migration |
| `backend/app/api/routes/thumbnails.py` | REST API |
| `backend/app/jobs/worker.py` | Dispatch + stale reclaim |
| `backend/app/config.py` | `stale_thumbnail_fetch_seconds` |
| `frontend/src/app/thumbnails/page.tsx` | Acquire UI |
| `frontend/src/components/Nav.tsx` | Thumbnails link |
| `frontend/src/lib/api.ts` | Client helpers |

---

### Task 1: Unit helpers — hash, CDN fallbacks, image meta

**Files:**
- Create: `backend/app/thumbnails/__init__.py` (empty or exports)
- Create: `backend/app/thumbnails/acquire.py`
- Test: `backend/tests/unit/test_thumbnail_acquire.py`

**Interfaces:**
- Produces:
  - `JOB_TYPE = "fetch_thumbnail"`
  - `ENQUEUE_MAX = 30`
  - `ACTIVE_JOB`, `SETTLED_JOB`, `CLEARED_JOB` (same frozensets/string as content analysis)
  - `image_hash(data: bytes) -> str`
  - `cdn_fallback_urls(youtube_video_id: str, primary_url: str | None) -> list[str]` — unique ordered URLs to try
  - `parse_image_meta(data: bytes) -> tuple[int, int, str]` — `(width, height, file_format)` using Pillow; raise `ValueError` if unreadable

- [ ] **Step 1: Write failing unit tests**

```python
# backend/tests/unit/test_thumbnail_acquire.py
from app.thumbnails.acquire import cdn_fallback_urls, image_hash, parse_image_meta


def test_image_hash_stable():
    assert image_hash(b"abc") == image_hash(b"abc")
    assert image_hash(b"abc") != image_hash(b"abd")


def test_cdn_fallback_includes_primary_first_and_ladder():
    urls = cdn_fallback_urls("dQw4w9WgXcQ", "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg")
    assert urls[0].endswith("maxresdefault.jpg")
    assert any("hqdefault.jpg" in u for u in urls)
    assert len(urls) == len(set(urls))


def test_cdn_fallback_without_primary_still_has_ladder():
    urls = cdn_fallback_urls("abcdefghijk", None)
    assert urls[0].endswith("maxresdefault.jpg")
    assert len(urls) >= 4


def test_parse_image_meta_jpeg():
    # 1x1 JPEG
    import base64
    jpeg = base64.b64decode(
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
        "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
        "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIA"
        "AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAn/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEB"
        "AQAAAAAAAAAAAAAAAAAAAAX/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIQAxAAAAGfAP/E"
        "ABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAQUCf//EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gIA"
        "EQIBAT8Bf//EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQMBAT8Bf//Z"
    )
    w, h, fmt = parse_image_meta(jpeg)
    assert w >= 1 and h >= 1
    assert fmt in {"jpeg", "jpg"}
```

- [ ] **Step 2: Run tests — expect fail**

```bash
cd backend && source .venv/bin/activate && pytest tests/unit/test_thumbnail_acquire.py -v
```

Expected: FAIL (module missing)

- [ ] **Step 3: Implement helpers + add Pillow**

Add to `backend/pyproject.toml` dependencies: `"Pillow>=10.0.0"`

```python
# backend/app/thumbnails/__init__.py
"""Phase 5 thumbnail intelligence."""

# backend/app/thumbnails/acquire.py
from __future__ import annotations

import hashlib
from io import BytesIO

from PIL import Image

from app.content.analysis import (
    ACTIVE_JOB,
    CLEARED_JOB,
    ENQUEUE_MAX,
    SETTLED_JOB,
    pick_cohort15,
)

JOB_TYPE = "fetch_thumbnail"
SOURCE = "youtube_cdn"

_CDN_SUFFIXES = (
    "maxresdefault.jpg",
    "sddefault.jpg",
    "hqdefault.jpg",
    "mqdefault.jpg",
    "default.jpg",
)


def image_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cdn_fallback_urls(youtube_video_id: str, primary_url: str | None) -> list[str]:
    yid = (youtube_video_id or "").strip()
    out: list[str] = []
    seen: set[str] = set()

    def add(u: str | None) -> None:
        if not u:
            return
        u = u.strip()
        if not u or u in seen:
            return
        seen.add(u)
        out.append(u)

    add(primary_url)
    if yid:
        for suf in _CDN_SUFFIXES:
            add(f"https://i.ytimg.com/vi/{yid}/{suf}")
    return out


def parse_image_meta(data: bytes) -> tuple[int, int, str]:
    if not data:
        raise ValueError("empty image")
    img = Image.open(BytesIO(data))
    w, h = img.size
    fmt = (img.format or "jpeg").lower()
    if fmt == "jpg":
        fmt = "jpeg"
    return int(w), int(h), fmt
```

- [ ] **Step 4: Install + pass tests**

```bash
cd backend && source .venv/bin/activate && pip install -e ".[dev]" && pytest tests/unit/test_thumbnail_acquire.py -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/pyproject.toml backend/app/thumbnails backend/tests/unit/test_thumbnail_acquire.py
git commit -m "$(cat <<'EOF'
feat(thumbnails): add 5A acquire helpers and unit tests

EOF
)"
```

---

### Task 2: Model + Alembic 009

**Files:**
- Create: `backend/app/models/thumbnail.py`
- Modify: `backend/app/models/__init__.py` — export `ThumbnailAsset`
- Create: `backend/alembic/versions/009_thumbnail_assets.py`
- Test: `backend/tests/unit/test_thumbnail_model_import.py` (smoke) or cover via migration in Task 6

**Interfaces:**
- Produces: `ThumbnailAsset` mapped to `thumbnail_assets` with columns from spec 5A
- Partial unique index: one `is_current` per `video_id` where `is_current IS TRUE`

- [ ] **Step 1: Write model**

```python
# backend/app/models/thumbnail.py
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ThumbnailAsset(Base):
    __tablename__ = "thumbnail_assets"
    __table_args__ = (
        Index(
            "uq_thumbnail_assets_video_current",
            "video_id",
            unique=True,
            postgresql_where=__import__("sqlalchemy").text("is_current IS TRUE"),
        ),
        Index("ix_thumbnail_assets_channel_id", "channel_id"),
        Index("ix_thumbnail_assets_video_id", "video_id"),
        Index("ix_thumbnail_assets_image_hash", "image_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    image_bytes: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    file_format: Mapped[str] = mapped_column(String(32), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    image_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="youtube_cdn")
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
```

Note: Prefer defining the partial unique index in Alembic with `postgresql_where=sa.text("is_current IS TRUE")` rather than the awkward `__import__` above — keep model `__table_args__` with non-partial indexes only if cleaner; migration is source of truth for partial unique.

Cleaner model `__table_args__`:

```python
    __table_args__ = (
        Index("ix_thumbnail_assets_channel_id", "channel_id"),
        Index("ix_thumbnail_assets_video_id", "video_id"),
        Index("ix_thumbnail_assets_image_hash", "image_hash"),
    )
```

- [ ] **Step 2: Export from `models/__init__.py`**

Add import + `"ThumbnailAsset"` to `__all__`.

- [ ] **Step 3: Migration 009**

```python
# backend/alembic/versions/009_thumbnail_assets.py
"""Phase 5A: thumbnail_assets BYTEA store.

Revision ID: 009_thumbnail_assets
Revises: 008_content_structure
Create Date: 2026-09-06
"""

from alembic import op
import sqlalchemy as sa

revision = "009_thumbnail_assets"
down_revision = "008_content_structure"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "thumbnail_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("video_id", sa.String(36), sa.ForeignKey("videos.id"), nullable=False),
        sa.Column("channel_id", sa.String(36), sa.ForeignKey("channels.id"), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("image_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("file_format", sa.String(32), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("image_hash", sa.String(64), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_thumbnail_assets_channel_id", "thumbnail_assets", ["channel_id"])
    op.create_index("ix_thumbnail_assets_video_id", "thumbnail_assets", ["video_id"])
    op.create_index("ix_thumbnail_assets_image_hash", "thumbnail_assets", ["image_hash"])
    op.create_index(
        "uq_thumbnail_assets_video_current",
        "thumbnail_assets",
        ["video_id"],
        unique=True,
        postgresql_where=sa.text("is_current IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index("uq_thumbnail_assets_video_current", table_name="thumbnail_assets")
    op.drop_index("ix_thumbnail_assets_image_hash", table_name="thumbnail_assets")
    op.drop_index("ix_thumbnail_assets_video_id", table_name="thumbnail_assets")
    op.drop_index("ix_thumbnail_assets_channel_id", table_name="thumbnail_assets")
    op.drop_table("thumbnail_assets")
```

- [ ] **Step 4: Commit**

```bash
git add backend/app/models/thumbnail.py backend/app/models/__init__.py backend/alembic/versions/009_thumbnail_assets.py
git commit -m "$(cat <<'EOF'
feat(thumbnails): add thumbnail_assets model and migration 009

EOF
)"
```

---

### Task 3: Pipeline + worker dispatch

**Files:**
- Create: `backend/app/thumbnails/pipeline.py`
- Modify: `backend/app/config.py` — add `stale_thumbnail_fetch_seconds: int = 3600`
- Modify: `backend/app/jobs/worker.py` — reclaim + dispatch `fetch_thumbnail`
- Test: `backend/tests/unit/test_thumbnail_pipeline_pure.py` for eligibility predicate if extracted; integration in Task 6

**Interfaces:**
- Consumes: `ThumbnailAsset`, `image_hash`, `cdn_fallback_urls`, `parse_image_meta`, `pick_cohort15`, `JOB_TYPE`, `ENQUEUE_MAX`
- Produces:
  - `list_eligible_videos(db, channel_id) -> list[Video]`
  - `current_asset(db, video_id) -> ThumbnailAsset | None`
  - `enqueue_for_videos(db, channel_id, video_ids) -> list[IngestionJob]`
  - `enqueue_cohort15(db, channel_id) -> list[IngestionJob]`
  - `coverage_for_channel(db, channel_id) -> dict`
  - `clear_settled_jobs(db, channel_id) -> int`
  - `fetch_one(db, job, *, client: httpx.Client | None = None) -> None`

- [ ] **Step 1: Implement `pipeline.py`** (mirror `app/content/pipeline.py` enqueue patterns)

Key worker logic for `fetch_one`:

1. Resolve `Video` by `job.input_ref` (= `youtube_video_id`) + `job.channel_id`
2. Build URL list via `cdn_fallback_urls(video.youtube_video_id, video.thumbnail_url)`
3. For each URL: `client.get(url, follow_redirects=True, timeout=30)`; accept if status 200 and `Content-Type` starts with `image/` or body parses via `parse_image_meta`
4. On success: `h = image_hash(body)`; if `current_asset` has same hash and `status==stored` → mark job completed, set progress skipped, return
5. Else: set prior current `is_current=False`; insert new `ThumbnailAsset` with `version = prior.version+1 or 1`, `is_current=True`, `status=stored`, bytes, dims, `retrieved_at=now_utc()`
6. On all URLs fail: job `failed` or record `unavailable` — prefer job status `failed` with error text; do not delete prior asset
7. Never modify `video.thumbnail_url`

Use `httpx.Client` injectable for tests. Default construct inside `fetch_one` if `client is None`.

Coverage dict keys: `eligible`, `stored`, `missing`, `failed`, `unavailable`, `pending` (open jobs count optional — match frameworks style: eligible/stored/missing/failed/pending).

UI asset status for a video:
- open job → pending/running/failed from job
- else current asset status or `missing`

- [ ] **Step 2: Wire worker**

In `reclaim` loop add:

```python
reclaim_stale_jobs(db, settings.stale_thumbnail_fetch_seconds, job_type="fetch_thumbnail")
```

In dispatch:

```python
elif job.job_type == "fetch_thumbnail":
    from app.thumbnails.pipeline import fetch_one as fetch_thumbnail
    fetch_thumbnail(db, job)
```

- [ ] **Step 3: Unit test URL try order with mocked httpx** (optional in this task) — at minimum:

```python
# backend/tests/unit/test_thumbnail_cdn_order.py
from app.thumbnails.acquire import cdn_fallback_urls

def test_primary_deduped_from_ladder():
    primary = "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"
    urls = cdn_fallback_urls("abc12345678", primary)
    assert urls.count(primary) == 1
```

- [ ] **Step 4: Commit**

```bash
git add backend/app/thumbnails/pipeline.py backend/app/config.py backend/app/jobs/worker.py backend/tests/unit/test_thumbnail_cdn_order.py
git commit -m "$(cat <<'EOF'
feat(thumbnails): fetch_thumbnail pipeline and worker dispatch

EOF
)"
```

---

### Task 4: API routes + schemas

**Files:**
- Create: `backend/app/api/routes/thumbnails.py`
- Modify: `backend/app/main.py` — `include_router(thumbnails_router, prefix="/api")`
- Modify: `backend/app/schemas/__init__.py` — add Pydantic models (or define in route module if preferred; prefer schemas package for consistency)

**Interfaces:**
- `GET /channels/{channel_id}/thumbnails/coverage` → `ThumbnailCoverage`
- `GET /channels/{channel_id}/thumbnails/videos` → `list[ThumbnailVideoRow]`
- `GET /channels/{channel_id}/thumbnails/jobs?limit=`
- `POST /channels/{channel_id}/thumbnails/acquire` body `{ video_ids?: string[], mode: "selected"|"cohort15" }`
- `POST /channels/{channel_id}/thumbnails/jobs/clear`
- `GET /channels/{channel_id}/thumbnails/assets/{asset_id}/image` → `Response(content=bytes, media_type=...)`

`ThumbnailVideoRow` fields: `id`, `title`, `youtube_video_id`, `thumbnail_url`, `relative_performance`, `performance_bucket`, `asset_status`, `asset_id`, `width`, `height`, `image_hash`, `version`, `published_at`

Image endpoint: 404 if asset missing or wrong channel; `media_type` from `image/{file_format}` (`jpeg` → `image/jpeg`).

- [ ] **Step 1: Implement routes mirroring `frameworks.py` acquire/analyze patterns**
- [ ] **Step 2: Register router in `main.py`**
- [ ] **Step 3: Commit**

```bash
git add backend/app/api/routes/thumbnails.py backend/app/main.py backend/app/schemas/__init__.py
git commit -m "$(cat <<'EOF'
feat(thumbnails): add 5A acquire API and image stream endpoint

EOF
)"
```

---

### Task 5: Frontend Acquire tab

**Files:**
- Modify: `frontend/src/components/Nav.tsx` — add `{ href: "/thumbnails", label: "Thumbnails" }`
- Modify: `frontend/src/lib/api.ts` — types + `thumbnailsCoverage`, `thumbnailsVideos`, `thumbnailsJobs`, `thumbnailsAcquire`, `thumbnailsClearJobs`, `thumbnailAssetImageUrl(channelId, assetId)`
- Create: `frontend/src/app/thumbnails/page.tsx`

**UI requirements:**
- Channel picker (copy Frameworks pattern)
- Tabs: Acquire (active) | Inspect (disabled) | Cohorts (disabled)
- Coverage strip
- Selectable video table with checkbox, title, rel perf, bucket, asset status, dims
- When `asset_id` present: `<img src={api.thumbnailAssetImageUrl(...)} alt="" />` (small thumb)
- Else if `thumbnail_url`: CDN img with `referrerPolicy="no-referrer"`
- Buttons: Acquire selected, Acquire 15, Clear settled
- Job queue sorted like Frameworks
- Short mute note: “Relative performance only — not CTR.”

Image URL helper:

```ts
thumbnailAssetImageUrl: (channelId: string, assetId: string) =>
  `${API_BASE}/api/channels/${channelId}/thumbnails/assets/${assetId}/image`,
```

(`API_BASE` = `process.env.NEXT_PUBLIC_API_URL` or existing constant in `api.ts`)

- [ ] **Step 1: Nav + api.ts**
- [ ] **Step 2: page.tsx Acquire UI**
- [ ] **Step 3: Manual smoke** — open `http://localhost:3000/thumbnails`, pick Willie, see eligible rows
- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/Nav.tsx frontend/src/lib/api.ts frontend/src/app/thumbnails/page.tsx
git commit -m "$(cat <<'EOF'
feat(thumbnails): add Acquire tab UI for Phase 5A

EOF
)"
```

---

### Task 6: Integration test + migrate + verify

**Files:**
- Create: `backend/tests/integration/test_thumbnail_acquire_pipeline.py`
- Modify: `README.md` — Phase 5A row under “Where the product is”

**Interfaces:** Uses test DB fixtures pattern from `test_content_analysis_pipeline.py` / frameworks tests.

- [ ] **Step 1: Write integration test**

```python
# Outline — follow existing integration fixture style:
# 1. Insert channel + long_form video with youtube_video_id + thumbnail_url
# 2. Mock httpx: first URL 404, second returns minimal JPEG bytes
# 3. enqueue + fetch_one → asset stored, is_current True, hash set
# 4. fetch_one again with same bytes → skip (no second version)
# 5. fetch_one with different bytes → version 2, old is_current False
# 6. GET image endpoint returns 200 and jpeg bytes
```

Use dependency override or pass mock client into `fetch_one`.

- [ ] **Step 2: Run migration**

```bash
cd backend && source .venv/bin/activate && alembic upgrade head
```

Expected: `009_thumbnail_assets` applied

- [ ] **Step 3: Run tests**

```bash
pytest tests/unit/test_thumbnail_acquire.py tests/unit/test_thumbnail_cdn_order.py tests/integration/test_thumbnail_acquire_pipeline.py -q
```

Expected: all PASS

- [ ] **Step 4: Update README Phase 5A = Done (Acquire only); 5B/5C not started**
- [ ] **Step 5: Commit**

```bash
git add backend/tests/integration/test_thumbnail_acquire_pipeline.py README.md
git commit -m "$(cat <<'EOF'
test(thumbnails): integration for acquire pipeline; document 5A

EOF
)"
```

---

## Spec coverage (self-review)

| Spec 5A item | Task |
|---|---|
| Postgres BYTEA assets | 2, 3 |
| Append-only + is_current + version | 2, 3, 6 |
| Hash skip | 3, 6 |
| CDN quality ladder | 1, 3 |
| fetch_thumbnail job + stale | 3 |
| Cap 30 / Acquire 15 | 3, 4 |
| Coverage + videos + clear APIs | 4 |
| Stream image endpoint | 4, 5, 6 |
| Nav + Acquire UI + disabled tabs | 5 |
| No vision / no Inspect claim | 5 |
| Never overwrite thumbnail_url | 3, 6 |

## Out of this plan

5B vision extract, 5C cohorts, `analyze_thumbnail` job, `thumbnail_analyses` table.

---

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-09-06-phase5a-thumbnail-acquire.md`.

**Two execution options:**

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks  
2. **Inline Execution** — run tasks in this session with checkpoints  

Which approach?
