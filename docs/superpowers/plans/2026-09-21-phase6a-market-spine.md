# Phase 6A Market Spine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Spec: `docs/superpowers/specs/2026-09-21-phase6-market-intelligence-design.md` (6A only).

**Goal:** Ship Market → Overview + Outliers: workspace-scoped unified video rows, channel cohort tags, outlier radar — no LLM, no pattern/demand boards yet.

**Architecture:** Read-model joins over existing Phase 1–5 tables; thin `channel_market_cohorts` config table; new `/api/market/*` routes + `/market` UI. Reuse `cohort_key_for_bucket`, `classify_title`, `is_structured`, `completed_analysis_for_hash`.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Next.js (app router), Postgres

## Global Constraints

- Workspace isolation: all queries filter `channels.workspace_id == ctx.workspace_id`
- Performance: `all_longform` + current `calculation_version` only
- `taxonomy_version = cross_channel_taxonomy_v1` on payloads
- No opportunity language; association ≠ CTR
- Patterns / Demand / Map tabs visible but disabled (“Unlocks in 6B/6C”)
- Commits only when the user asks
- Next migration: `down_revision = "013_private_video_isolation"`

## File map

| File | Responsibility |
|---|---|
| `backend/app/market/__init__.py` | Package |
| `backend/app/market/constants.py` | `TAXONOMY_VERSION`, cohort enum |
| `backend/app/market/join.py` | Build unified rows + overview counts |
| `backend/app/market/cohorts.py` | Get/set channel market cohorts |
| `backend/app/models/market.py` | `ChannelMarketCohort` |
| `backend/alembic/versions/014_channel_market_cohorts.py` | Migration |
| `backend/app/api/routes/market.py` | REST |
| `backend/app/schemas/__init__.py` | Market DTOs |
| `backend/app/main.py` | Mount router |
| `backend/tests/unit/test_market_join.py` | Unit helpers |
| `backend/tests/integration/test_market_api.py` | Workspace-scoped API |
| `frontend/src/lib/api.ts` | Client |
| `frontend/src/components/Nav.tsx` | Market link |
| `frontend/src/app/(app)/market/page.tsx` | Overview + Outliers UI |

---

### Task 1: Constants + cohort model + migration

**Files:**
- Create: `backend/app/market/__init__.py`, `constants.py`, `models` export
- Create: `backend/app/models/market.py`
- Create: `backend/alembic/versions/014_channel_market_cohorts.py`
- Modify: `backend/app/models/__init__.py`

**Produces:**
- `TAXONOMY_VERSION = "cross_channel_taxonomy_v1"`
- `COHORT_VALUES = frozenset({"market_leader", "emerging_challenger", "control"})`
- `ChannelMarketCohort(workspace_id, channel_id, cohort, updated_at)` unique `(workspace_id, channel_id)`

- [x] **Step 1:** Add model + migration `014` with `down_revision = "013_private_video_isolation"`
- [x] **Step 2:** `alembic upgrade head`
- [x] **Step 3:** Export from `models/__init__.py`

---

### Task 2: Join + overview logic + unit tests

**Files:**
- Create: `backend/app/market/join.py`, `cohorts.py`
- Create: `backend/tests/unit/test_market_join.py`

**Produces:**
- `list_workspace_channel_ids(db, workspace_id) -> list[str]`
- `get_cohort_map(db, workspace_id) -> dict[str, str | None]`
- `upsert_cohort(db, workspace_id, channel_id, cohort: str | None) -> None` — None deletes/clears to unassigned
- `build_overview(db, workspace_id) -> dict`
- `iter_market_videos(db, workspace_id, *, filters) -> list[dict]` — unified rows
- Filters: `min_relative_performance`, `cohort`, `channel_ids`, `published_after/before`, `has_structure`, `has_thumb_analysis`, `prefer_emerging` (filter emerging only), `limit`, `offset`, `sort` (`rel_perf` default)

Join recipe per video (long_form + perf row):
1. Channel in workspace, not archived
2. Left join structure summary if `is_structured`
3. Left join thumb analysis via current stored asset + `completed_analysis_for_hash`
4. `title_formula = classify_title(title)` always
5. `channel_cohort` from map or null

- [x] **Step 1:** Unit-test generality-independent helpers (e.g. empty workspace overview zeros)
- [x] **Step 2:** Implement join.py / cohorts.py
- [x] **Step 3:** Pass unit tests

---

### Task 3: API + schemas

**Files:**
- Create: `backend/app/api/routes/market.py`
- Modify: `schemas/__init__.py`, `main.py`
- Create: `backend/tests/integration/test_market_api.py`

**Endpoints:**
- `GET /api/market/overview` → counts + versions
- `GET /api/market/videos` — query params for filters; returns `{ items, total, taxonomy_version }`
- `GET /api/market/outliers` — same as videos with defaults `min_relative_performance=2.0`, sort rel_perf desc
- `GET /api/market/channel-cohorts` → list `{ channel_id, title, cohort }`
- `PUT /api/market/channel-cohorts` body `{ assignments: [{ channel_id, cohort }] }` — validate channel in workspace; cohort null or in COHORT_VALUES

- [x] **Step 1:** Schemas
- [x] **Step 2:** Routes with `get_workspace_context`
- [x] **Step 3:** Integration test: two workspaces — A cannot see B’s videos; overview counts scoped

---

### Task 4: Frontend Market UI

**Files:**
- Modify: `Nav.tsx` — add Market `/market`
- Modify: `api.ts`
- Create: `frontend/src/app/(app)/market/page.tsx`

**UI:**
- Tabs: Overview (default), Outliers; Patterns/Demand/Map disabled soon
- Overview: count chips + association copy + taxonomy footer
- Outliers: filters (min ×, cohort, channels, has structure/thumb) + table; link row to `/videos/{id}` or frameworks/thumbnails with channel query
- Channel cohort editor: simple select per channel on Overview or Outliers sidebar

- [x] **Step 1:** api.ts types + methods
- [x] **Step 2:** page + Nav
- [x] **Step 3:** Manual — login to wrightechsolutions workspace → Market → see 10 channels / outliers

---

### Task 5: README + progress

- Update README Phase 6A status
- Update `.superpowers/sdd/progress.md` if used

---

## Self-review vs 6A spec

| Spec | Task |
|---|---|
| Unified record query | 2 |
| Channel cohorts table | 1, 3 |
| Overview + Outliers | 3, 4 |
| taxonomy_version | 2, 3 |
| No LLM / no 6B–6C | all |
| Workspace isolation | 3 |

**What’s next (not this plan):** 6B Patterns boards.
