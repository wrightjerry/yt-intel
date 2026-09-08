# Multi-tenant Auth & Private Workspaces Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Invite-only Supabase Auth + per-user workspaces with private channel copies so closed-beta testers cannot see each other’s data.

**Architecture:** Supabase JWT on every API call → FastAPI resolves/creates personal workspace → all channel/job/usage queries scoped by `workspace_id`. Child tables inherit isolation via `channel_id`. Soft caps limit shared YouTube/AI spend.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, PyJWT, Supabase Auth, Next.js (`@supabase/ssr` / `@supabase/supabase-js`), Postgres

**Spec:** `docs/superpowers/specs/2026-09-08-multi-tenant-auth-design.md`

## Global Constraints

- Private copies: unique `(workspace_id, youtube_channel_id)` — not global unique on `youtube_channel_id`
- Cross-tenant access → **404** (not 403)
- Missing/invalid JWT → **401**
- Protect all `/api/*` except `GET /api/health` (and app `GET /`)
- Soft caps via env: max channels 10, max jobs/day 50, max thumbnail analyze/day 30
- Thumbnail image endpoint requires same bearer auth
- No MongoDB; no custom password auth; no team UI yet
- Commits only when the user asks
- Local/tests: `AUTH_DISABLED=true` skips JWT and uses a fixed dev workspace (documented); production must leave it false

## File map

| File | Responsibility |
|---|---|
| `backend/app/models/workspace.py` | `Workspace`, `WorkspaceMember` |
| `backend/app/models/channel.py` | Add `workspace_id`; composite unique |
| `backend/app/models/job.py` | `workspace_id` on `IngestionJob`, `ApiUsage` |
| `backend/app/models/__init__.py` | Export new models |
| `backend/alembic/versions/011_workspaces.py` | Migration + backfill default workspace |
| `backend/app/config.py` | Supabase/auth/cap settings |
| `backend/app/auth/context.py` | `WorkspaceContext` dataclass |
| `backend/app/auth/deps.py` | JWT verify + bootstrap workspace FastAPI deps |
| `backend/app/auth/ownership.py` | `require_channel`, `require_video`, `require_job` → 404 |
| `backend/app/auth/caps.py` | Soft cap checks → 429 |
| `backend/app/api/routes/*.py` | Wire deps + filter lists by workspace |
| `backend/app/ingestion/**` / pipelines | Stamp `workspace_id` on new jobs |
| `.env.example` | New env keys |
| `frontend/src/lib/supabase/*` | Browser/server Supabase clients |
| `frontend/src/lib/api.ts` | Attach bearer; 401 handling |
| `frontend/src/app/login/page.tsx` | Magic-link login |
| `frontend/src/middleware.ts` | Gate app routes |
| `frontend/src/app/layout.tsx` / `Nav.tsx` | Session + logout |
| `backend/tests/unit/test_ownership.py` | Ownership 404 helper |
| `backend/tests/unit/test_caps.py` | Cap math |
| `backend/tests/integration/test_workspace_isolation.py` | Two workspaces isolation |

---

### Task 1: Schema — workspaces + tenant FKs

**Files:**
- Create: `backend/app/models/workspace.py`
- Modify: `backend/app/models/channel.py`, `job.py`, `__init__.py`
- Create: `backend/alembic/versions/011_workspaces.py`
- Test: `backend/tests/unit/test_workspace_models.py` (import/metadata smoke) + migrate locally

**Interfaces:**
- Produces: `Workspace(id, name, created_at)`, `WorkspaceMember(id, workspace_id, user_id, role)`, `Channel.workspace_id`, `IngestionJob.workspace_id`, `ApiUsage.workspace_id`

- [ ] **Step 1: Add models**

```python
# backend/app/models/workspace.py
class Workspace(Base, TimestampMixin):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)

class WorkspaceMember(Base, TimestampMixin):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_workspace_user"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36), ForeignKey("workspaces.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)  # Supabase auth.users id
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="owner")
```

Channel: drop `unique=True` on `youtube_channel_id`; add `workspace_id` FK + `UniqueConstraint("workspace_id", "youtube_channel_id")`.

Jobs/usage: add nullable-then-backfilled `workspace_id` FK.

- [ ] **Step 2: Alembic `011_workspaces`**
  - Create `workspaces`, `workspace_members`
  - Insert default workspace `00000000-0000-0000-0000-000000000001` name `Legacy`
  - Add nullable `workspace_id` columns; backfill to default; set NOT NULL
  - Drop old unique on `channels.youtube_channel_id`; add composite unique
  - `down_revision = "010_thumbnail_analyses"`

- [ ] **Step 3: Run migration**

```bash
cd backend && source .venv/bin/activate && alembic upgrade head
```

Expected: upgrade succeeds.

- [ ] **Step 4: Export models from `__init__.py`**

---

### Task 2: Auth deps + workspace bootstrap

**Files:**
- Create: `backend/app/auth/__init__.py`, `context.py`, `deps.py`
- Modify: `backend/app/config.py`, `.env.example`
- Test: `backend/tests/unit/test_auth_deps.py`

**Interfaces:**
- Produces:
  - `WorkspaceContext(user_id: str, workspace_id: str, email: str | None)`
  - `get_workspace_context(db, credentials) -> WorkspaceContext`
  - Settings: `supabase_jwt_secret`, `supabase_url`, `auth_disabled`, `dev_workspace_id`

- [ ] **Step 1: Failing unit test — bootstrap creates workspace**

```python
def test_ensure_workspace_creates_personal(db_session):
    ctx = ensure_workspace_for_user(db_session, user_id="user-a", email="a@example.com")
    assert ctx.workspace_id
    again = ensure_workspace_for_user(db_session, user_id="user-a", email="a@example.com")
    assert again.workspace_id == ctx.workspace_id
```

- [ ] **Step 2: Implement `ensure_workspace_for_user` + JWT decode**
  - Verify HS256 with `supabase_jwt_secret` (Supabase legacy JWT secret) or document JWKS later
  - Claims: `sub`, optional `email`
  - `AUTH_DISABLED=true`: return context for `dev_workspace_id` (default legacy UUID) without JWT — **tests/local only**

- [ ] **Step 3: `Depends(get_workspace_context)` ready for routers**

- [ ] **Step 4: Run unit tests**

```bash
pytest backend/tests/unit/test_auth_deps.py -q
```

---

### Task 3: Ownership helpers + soft all API routes

**Files:**
- Create: `backend/app/auth/ownership.py`
- Modify: `backend/app/api/routes/channels.py`, `comments.py`, `frameworks.py`, `thumbnails.py`
- Modify: every `IngestionJob(` enqueue site to set `workspace_id=channel.workspace_id` (or ctx)
- Test: `backend/tests/unit/test_ownership.py` + integration isolation

**Interfaces:**
- Produces:
  - `require_channel(db, workspace_id, channel_id) -> Channel`  # 404
  - `require_video(db, workspace_id, video_id) -> Video`
  - `require_job(db, workspace_id, job_id) -> IngestionJob`

- [ ] **Step 1: Unit tests for require_* 404 vs ok**

- [ ] **Step 2: Implement ownership helpers**

- [ ] **Step 3: Wire routes**
  - `list_channels` / overviews / open_jobs / quota: filter `workspace_id == ctx.workspace_id`
  - Replace bare `db.get(Channel, id)` with `require_channel`
  - `health` stays public (no auth dep)
  - `thumbnails_asset_image`: require auth + ownership

- [ ] **Step 4: Stamp `workspace_id` on all job creates** (channels ingest, transcripts, comments, frameworks, thumbnails pipelines)

- [ ] **Step 5: Integration test two workspaces**

```python
def test_user_b_cannot_read_user_a_channel(...):
    # create ws A/B, channel under A with same youtube id allowed under B
    # list as B empty; get A id as B → 404
```

---

### Task 4: Soft caps

**Files:**
- Create: `backend/app/auth/caps.py`
- Modify: `config.py`, enqueue endpoints (`add_channel`, job posts)
- Test: `backend/tests/unit/test_caps.py`

**Interfaces:**
- `assert_can_add_channel(db, workspace_id)` 
- `assert_can_enqueue_job(db, workspace_id)`
- `assert_can_enqueue_thumbnail_analyze(db, workspace_id)`
- Raise `HTTPException(429, detail=...)`

Defaults: `workspace_max_channels=10`, `workspace_max_jobs_per_day=50`, `workspace_max_thumbnail_analyze_per_day=30`

- [ ] **Step 1: Unit tests for counts**
- [ ] **Step 2: Implement + call from add_channel and major enqueue routes**
- [ ] **Step 3: pytest caps**

---

### Task 5: Frontend — Supabase login + bearer

**Files:**
- Create: `frontend/src/lib/supabase/client.ts`, `middleware.ts` helpers as needed
- Create: `frontend/src/app/login/page.tsx`
- Create: `frontend/src/middleware.ts`
- Modify: `frontend/src/lib/api.ts`, `layout.tsx`, `Nav.tsx`
- Modify: `frontend/package.json` (add `@supabase/supabase-js`, `@supabase/ssr`)
- Create/update: `frontend/.env.local.example` with `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`

- [ ] **Step 1: Install deps**

```bash
cd frontend && npm install @supabase/supabase-js @supabase/ssr
```

- [ ] **Step 2: Login page — `signInWithOtp({ email })`**

- [ ] **Step 3: Middleware — redirect unauthenticated to `/login` (except `/login`)**

- [ ] **Step 4: `api.ts` — get session access_token; set `Authorization`; on 401 redirect `/login`**

- [ ] **Step 5: Nav logout via `supabase.auth.signOut()`**

- [ ] **Step 6: Manual smoke — with `AUTH_DISABLED` API still works for local if frontend also has bypass note; for real auth need Supabase project**

For local without Supabase: document setting `AUTH_DISABLED=true` on API and a temporary frontend flag `NEXT_PUBLIC_AUTH_DISABLED=true` that skips middleware and omits bearer (API accepts). Production both false.

---

### Task 6: Docs + env wiring

**Files:**
- Modify: `README.md` (auth/setup section), `.env.example`

- [ ] Document invite-only Supabase setup, env vars, AUTH_DISABLED for local, deploy order from spec §8

---

## Spec coverage check

| Spec item | Task |
|---|---|
| workspaces + members | 1 |
| channel/job/usage workspace_id + composite unique | 1 |
| JWT + bootstrap | 2 |
| API scoping + 404 + thumbnail auth | 3 |
| Soft caps | 4 |
| Frontend login + bearer | 5 |
| README / env | 6 |
| Isolation tests | 3 |
| Deploy hosts | Docs only (ops after code) |

## Execution

User already approved go-ahead: **inline execution** in this session (executing-plans style), task-by-task with verification.
