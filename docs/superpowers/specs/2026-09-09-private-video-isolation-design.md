# yt-intel — Private video / analysis isolation (design)

**Date:** 2026-09-09  
**Status:** Approved in conversation  
**Goal:** Enforce the multi-tenant “private copies” rule so one workspace never inherits another’s videos, transcripts, audience, frameworks, or thumbnails.

## 1. Problem

Auth + `channels.workspace_id` scoping work, but:

- `videos` has global unique `youtube_video_id`
- ingest `upsert_video` finds by that id and reassigns `channel_id`
- child rows (transcripts, comments, content_*, thumbnail_*) hang off `video_id`

Result: last workspace to ingest a YouTube channel steals prior analysis.

Same class of bug: `comments.youtube_comment_id` is globally unique; `_upsert_comment` can reparent across videos.

## 2. Decisions locked

| Topic | Decision |
|---|---|
| Isolation model | Private copies via channel-scoped uniqueness (Approach 1) |
| Existing data | Full wipe of all channels + dependent content for every workspace (including Legacy) |
| Channel rows | Delete channels too — Competitors starts empty; users re-add |
| Keep | `workspaces`, `workspace_members`, auth users |
| Shared YouTube cache | Out of scope (already rejected) |
| RLS | Out of scope |

## 3. Schema

| Table | Change |
|---|---|
| `videos` | Drop `uq_videos_youtube_id`; add `uq_videos_channel_youtube (channel_id, youtube_video_id)` |
| `comments` | Drop `uq_comments_youtube_id`; add `uq_comments_video_youtube (video_id, youtube_comment_id)` |

Other uniques already scoped to `video_id` / `channel_id` remain.

## 4. App behavior

- `upsert_video`: lookup `filter_by(channel_id=channel.id, youtube_video_id=...)`; never reassign a row from another channel.
- `_upsert_comment`: lookup within `video_id`; never reassign across videos/workspaces.
- Keep existing JWT → workspace + `require_channel` / `require_video` (404 cross-tenant).
- No frontend product changes.

## 5. Hard reset (migration)

One-shot Alembic upgrade:

1. Settle/cancel active jobs as needed so purge can run.
2. Purge every channel (reuse dependency order from `app.channels.purge.purge_channel`) — deletes videos and all analysis children, jobs for that channel, then the channel row.
3. Clean orphan jobs / leftover usage if any.
4. Apply uniqueness constraint changes.

After migrate: every workspace has zero channels until re-ingest.

## 6. Testing

- Two workspaces ingest/persist the same `youtube_video_id` → two `Video` rows; upsert into B does not change A’s `channel_id` or counts.
- Same pattern for comments under two private video copies.
- Existing workspace isolation tests still pass (channel 404 cross-tenant).
- Bootstrap SQL scripts match new constraints for greenfield installs.

## 7. Success criteria

1. User A’s transcripts/audience/frameworks/thumbnails never appear for User B after both add the same YouTube channel.
2. Re-ingest in B does not empty or steal A’s videos.
3. Fresh DB after migration has no leftover competitor channels from the leak era.
4. Phase 1–5 product flows still work inside a single workspace.
