# Manual Topic → Production Entry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an additive Production entry so users can create a project from title + angle and run deeper topic-led 8A research without picking a Phase 7 opportunity.

**Architecture:** Thin `OpportunityCandidate` with `primary_source_kind="manual"` keeps the existing project FK. Research branches on `metadata_json.entry == "manual"`: multi-query DataForSEO news + organic, YouTube topic competitors, no tracked-channel titles. Opportunity → Create Video Project path stays unchanged.

**Tech Stack:** FastAPI, SQLAlchemy, OpenAI client, DataForSEO, YouTube Data API, Next.js frontend, pytest.

**Spec:** `docs/superpowers/specs/2026-10-25-manual-topic-production-entry-design.md`

## Global Constraints

- Additive only — do not change opportunity-based create/research behavior.
- Evidence → Claim → Script hard rule unchanged.
- Title min length 8; angle optional (empty → null).
- Create from-topic must not require OpenAI/DataForSEO.
- Manual opportunities excluded from default Opportunities list ranking.
- Caps: ≤5 derived queries; news total ≤12; organic total ≤12; YouTube ≤2 queries.

## File map

| File | Responsibility |
|---|---|
| `backend/app/production/constants.py` | Manual source kind, prompt ids, caps |
| `backend/app/production/manual.py` | Create from topic + query plan helpers |
| `backend/app/production/context.py` | `is_manual_project` / pack branch |
| `backend/app/production/pipeline.py` | Manual research gather branch |
| `backend/app/api/routes/production.py` | `POST .../from-topic` |
| `backend/app/api/routes/opportunities.py` | Exclude `manual` from list |
| `backend/app/production/__init__.py` | Export create helper |
| `frontend/src/lib/api.ts` | `productionCreateFromTopic` |
| `frontend/src/app/(app)/production/page.tsx` | New from topic UI |
| `frontend/src/app/(app)/production/[id]/page.tsx` | Manual badge |
| Tests under `backend/tests/unit/` and `integration/` | TDD coverage |

---

### Task 1: Create-from-topic backend (manual opportunity + project)

**Files:**
- Create: `backend/app/production/manual.py`
- Modify: `backend/app/production/constants.py`
- Modify: `backend/app/production/__init__.py`
- Test: `backend/tests/unit/test_production_manual.py`

**Interfaces:**
- Produces: `create_project_from_topic(db, workspace_id, *, title: str, angle: str | None) -> ProductionProject`
- Produces constants: `SOURCE_KIND_MANUAL = "manual"`, `MANUAL_TAXONOMY_VERSION`, `MANUAL_SCORING_VERSION`, `MANUAL_TITLE_MIN_LEN = 8`

- [ ] **Step 1: Write failing unit tests** for title validation, metadata `entry=manual`, opportunity `primary_source_kind=manual`, angle null when blank.

- [ ] **Step 2: Run tests — expect FAIL** (`create_project_from_topic` missing).

- [ ] **Step 3: Implement** `create_project_from_topic`: generate opportunity id → set `primary_source_ref=f"manual:{id}"` → canonical_key hash with retry suffix → create `ProductionProject` via same defaults as `create_project` with `metadata_json={"entry":"manual","manual_angle":...}`.

- [ ] **Step 4: Run tests — expect PASS**.

- [ ] **Step 5: Commit** `feat(production): create project from manual topic`

---

### Task 2: API route + integration test

**Files:**
- Modify: `backend/app/api/routes/production.py`
- Test: `backend/tests/integration/test_production_api.py` (add cases)

**Interfaces:**
- Consumes: `create_project_from_topic`
- Produces: `POST /api/production/projects/from-topic` body `{title, angle?}` → `ProductionProjectOut`

- [ ] **Step 1: Write failing integration test** — POST from-topic returns 200, project metadata entry manual; short title → 400; existing opportunity create still works.

- [ ] **Step 2: Implement** `CreateFromTopicIn` + route; map `ValueError` → 400.

- [ ] **Step 3: Run integration tests — PASS**.

- [ ] **Step 4: Commit** `feat(api): add production from-topic endpoint`

---

### Task 3: Manual research — query plan + source gather + research branch

**Files:**
- Modify: `backend/app/production/manual.py` (query plan)
- Modify: `backend/app/production/context.py`
- Modify: `backend/app/production/pipeline.py`
- Modify: `backend/app/production/constants.py` (PROMPT_MANUAL_QUERY_PLAN, caps)
- Test: `backend/tests/unit/test_production_manual.py` (+ gather helpers)
- Test: `backend/tests/unit/test_production_manual_research.py` or extend existing

**Interfaces:**
- Produces: `derive_manual_search_queries(client, model, title, angle) -> list[str]`
- Produces: `fallback_manual_search_queries(title, angle) -> list[str]`
- Produces: `pack_manual_context(...)` or branch inside pack / research
- Produces: `_gather_manual_sources(...)` used when project is manual

Behavior:
1. Detect manual via metadata or opportunity kind.
2. Pack context without workspace competitor titles.
3. Derive ≤5 queries (LLM then fallback).
4. Fetch news + organic across queries with total caps; YouTube topic titles via existing client/search pattern.
5. Claims / freshness / brief / architecture unchanged.
6. Competitor gap uses `topic_competitor_titles` in ctx (update `_competitor_gap` system text slightly for manual: use provided competitor titles + sources, not “workspace-only”).

- [ ] **Step 1: Failing tests** for fallback queries, manual detection, and that manual gather does not call workspace channel titles (mock).

- [ ] **Step 2: Implement** query helpers + research branch.

- [ ] **Step 3: Run unit tests — PASS**. Optional: mocked research job integration.

- [ ] **Step 4: Commit** `feat(production): deeper manual-topic research gather`

---

### Task 4: Exclude manual opportunities from Opportunities list

**Files:**
- Modify: `backend/app/api/routes/opportunities.py`
- Test: `backend/tests/integration/test_opportunities_api.py`

- [ ] **Step 1: Failing test** — manual kind opportunity not returned by GET `/api/opportunities`.

- [ ] **Step 2: Filter** `primary_source_kind != "manual"` in `list_opportunities`.

- [ ] **Step 3: PASS + commit** `fix(opportunities): hide manual shim rows from list`

---

### Task 5: Frontend — New from topic + Manual badge

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/app/(app)/production/page.tsx`
- Modify: `frontend/src/app/(app)/production/[id]/page.tsx`

- [ ] **Step 1: Add** `api.productionCreateFromTopic({ title, angle? })`.

- [ ] **Step 2: Production list** — button + form (title/angle), create → navigate to `/production/{id}`; update empty-state copy; show Manual badge when `metadata_json.entry === "manual"`.

- [ ] **Step 3: Detail page** — Manual topic badge near title/status.

- [ ] **Step 4: Commit** `feat(ui): new from topic on production list`

---

### Task 6: Verification

- [ ] Run: `cd backend && python -m pytest tests/unit/test_production_manual.py tests/integration/test_production_api.py tests/integration/test_opportunities_api.py -q` (plus any new unit file)
- [ ] Smoke: opportunity create path still works (existing test).
- [ ] Final commit if any fixups.

---

## Spec coverage checklist

| Spec requirement | Task |
|---|---|
| Additive from-topic entry | 1–2, 5 |
| Manual opportunity shim | 1 |
| Deeper multi-query news + organic + YouTube | 3 |
| No tracked-channel competitors by default | 3 |
| Same 8B/8C after approve | unchanged (no task) |
| Hide manual from opportunity rankings | 4 |
| Title min 8 / create without OpenAI | 1–2 |
