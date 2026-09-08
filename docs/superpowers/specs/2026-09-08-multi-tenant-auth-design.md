# yt-intel — Multi-tenant auth & private workspaces (design)

**Date:** 2026-09-08  
**Status:** Approved in conversation (architecture → testing)  
**Goal:** Closed beta (~10–20 invite-only users), each with their own account and fully private data. Deploy-ready tenancy before / alongside production hosting.

## 1. Decisions locked

| Topic | Decision |
|---|---|
| Audience | Closed beta, invite-only (no public signup) |
| Isolation | **Private copies** — two users adding the same YouTube channel get separate `channels` rows and separate jobs / AI / thumbnails |
| Auth + DB | **Supabase** (Auth + Postgres 16 / pgvector). Not MongoDB — app is already relational SQLAlchemy/Alembic/pgvector |
| Auth UX | Magic link / email invite via Supabase; no custom password system |
| Tenancy unit | **Workspace** (1:1 with user for beta; `workspace_members` allows teams later) |
| Frontend host | Vercel (Next.js) |
| API host | Always-on container (Railway or Render) — required for in-process job worker |
| Out of scope | Team sharing UI, shared YouTube cache, billing, per-user API keys, Mongo rewrite |

## 2. Architecture

```
Browser (Next.js + Supabase Auth)
    │  Authorization: Bearer <access_token>
    ▼
FastAPI  ── verify JWT (Supabase) ── resolve workspace_id
    │
    ▼
Postgres (Supabase): workspaces, membership, tenant-scoped channels/jobs/usage
    │
    ▼
In-process worker claims ingestion_jobs (rows carry workspace_id)
    │
    ▼
YouTube / Apify / Anthropic / Voyage  (shared app keys; per-workspace soft caps)
```

## 3. Schema

### New tables

- **`workspaces`**: `id` (UUID PK), `name`, `created_at`
- **`workspace_members`**: `workspace_id`, `user_id` (Supabase Auth UUID), `role` (`owner` for beta), unique `(workspace_id, user_id)`, index on `user_id`

### Changed tables

- **`channels`**: add `workspace_id` (NOT NULL, FK → workspaces). Replace global unique on `youtube_channel_id` with unique `(workspace_id, youtube_channel_id)`.
- **`ingestion_jobs`**: add `workspace_id` (NOT NULL, set on enqueue from channel or request context).
- **`api_usage`**: add `workspace_id` (nullable only if legacy rows; new rows always set).

### Unchanged (inherit isolation via `channel_id`)

videos, snapshots, metrics, transcripts, comments, classifications, embeddings, clusters, content_*, thumbnail_*.

### Bootstrap

On first authenticated request: if `user_id` has no membership → create workspace (`"{email}'s workspace"` or `"Personal"`) + `owner` membership. Return that `workspace_id` for the request.

### Migration note (existing local/dev data)

Single-tenant rows today have no workspace. Migration strategy: create a default workspace, backfill `workspace_id` on existing channels/jobs/usage, then enforce NOT NULL. Beta production can start empty.

## 4. Auth flow

1. Operator invites emails in Supabase dashboard (disable public signup).
2. User signs in via Next.js Supabase client (magic link).
3. Every API call from `frontend/src/lib/api.ts` sends `Authorization: Bearer <access_token>`.
4. FastAPI dependency: verify JWT → `user_id` → ensure workspace → `WorkspaceContext`.
5. Unauthenticated → **401**. Cross-tenant resource → **404** (do not reveal existence).

## 5. API rules

- Protect all `/api/*` except `GET /` and `GET /api/health` (or equivalent health).
- List/overview/quota/jobs endpoints: filter by `workspace_id`.
- Any `channel_id` / `video_id` / job id / thumbnail asset access: load entity, assert workspace ownership (via channel or job FK).
- Thumbnail image endpoint must not be world-readable (auth header or short-lived signed URL). Prefer requiring same bearer auth as JSON APIs for beta simplicity.
- Enqueue paths always stamp `workspace_id` on `ingestion_jobs`.

## 6. Soft caps (shared API keys)

Configurable env (defaults for beta):

| Cap | Default (suggested) | On exceed |
|---|---|---|
| Max channels per workspace | 10 | 429 |
| Max jobs enqueued per workspace per UTC day | 50 | 429 |
| Max thumbnail analyze jobs per day (optional) | 30 | 429 |

Shared `YOUTUBE_API_KEY` / Anthropic / Voyage / Apify remain process-level. Caps are the spend control for beta — not per-tenant keys.

## 7. Frontend

- Login / logout / session refresh via Supabase.
- Unauthenticated users never hit the main app shell.
- `request()` attaches bearer token; handle 401 → redirect to login.
- No change to product tabs beyond “you only see your channels.”

## 8. Deploy order (after code)

1. Supabase project: DB + Auth (invite-only) + `DATABASE_URL` + JWT secret for API  
2. Run Alembic against Supabase  
3. Deploy FastAPI (always-on) with env + CORS to Vercel origin  
4. Deploy Next.js with `NEXT_PUBLIC_SUPABASE_*` + `NEXT_PUBLIC_API_URL`  
5. Invite first testers; verify user A cannot see user B’s channel  

## 9. Testing

- Unit: JWT dependency mocks; ownership helper (same workspace / other workspace → 404).
- Integration (Postgres): two workspaces, add channel as A, assert B’s list empty and B’s get-by-id 404; uniqueness allows same `youtube_channel_id` in two workspaces.
- Manual: invite flow, magic link, enqueue job, caps return 429.

## 10. Non-goals / explicit rejects

- MongoDB or document-store rewrite  
- Shared channel cache across tenants  
- Cloudflare-only gate without app accounts  
- Building custom email/password auth for v1  

## 11. Success criteria

1. Invited user can sign in; uninvited cannot.  
2. Each user sees only their channels and jobs.  
3. Same YouTube channel can exist in two workspaces as separate rows.  
4. Unauthenticated API calls fail.  
5. Soft caps enforce without code redeploy (env).  
6. Existing Phase 1–5 product behavior works inside a workspace unchanged.
