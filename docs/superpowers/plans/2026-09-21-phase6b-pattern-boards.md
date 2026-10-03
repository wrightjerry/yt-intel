# Phase 6B Pattern Boards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Spec: `docs/superpowers/specs/2026-09-21-phase6-market-intelligence-design.md` (6B only).

**Goal:** Enable Market → Patterns with four deterministic boards (frameworks, titles, thumb archetypes, title↔thumb) plus evidence drill — no LLM, no opportunity copy.

**Architecture:** Aggregate over 6A unified market rows (`iter_market_videos` / join helpers). Pure Python group-by + generality labels. Thin `/api/market/patterns*` routes. Patterns tab with board sub-nav.

**Tech Stack:** FastAPI, SQLAlchemy, Next.js (existing Market page)

## Locked decisions

- Boards as **sub-tabs** inside Patterns (not one giant stack)
- Small sample: **show + badge** when `n < 10` or `channel_count < 3` (never fake zeros)
- Titles board: population = all long-form with perf; `title_alignment` only when structured
- Frameworks: require `is_structured`
- Thumb / title↔thumb: require `is_thumb_analyzed`
- Evidence: max 50 videos per pattern, sorted by rel perf desc
- Concentration badge when one channel ≥50% of `n`
- Commits only when user asks

## File map

| File | Responsibility |
|---|---|
| `backend/app/market/patterns.py` | Aggregate + generality + robustness_hint |
| `backend/app/market/join.py` | Reuse (no heavy rewrite) |
| `backend/app/api/routes/market.py` | Patterns endpoints |
| `backend/app/schemas/__init__.py` | Pattern DTOs |
| `backend/tests/unit/test_market_patterns.py` | Generality / concentration helpers |
| `backend/tests/integration/test_market_patterns_api.py` | Workspace-scoped boards |
| `frontend/src/lib/api.ts` | Client |
| `frontend/src/app/(app)/market/page.tsx` | Patterns UI |
| `README.md` | 6B status |

---

### Task 1: Pattern aggregation engine + unit tests

**Files:** Create `backend/app/market/patterns.py`, `backend/tests/unit/test_market_patterns.py`

**Produces:**
- `BOARD_KEYS = frameworks | titles | thumb_archetypes | title_thumb_rel`
- `classify_generality(n, channel_count, channels_positive) -> label`
- `concentration_flag(channel_shares) -> bool` (≥0.5)
- `robustness_hint(channel_count, n, channels_positive) -> dict` (components only)
- `build_pattern_board(db, workspace_id, board) -> { baseline, patterns[], taxonomy_version }`
- `pattern_evidence(db, workspace_id, board, label, limit=50) -> videos`

Metrics per pattern: label, n, channel_count, median_rel_perf, breakout_rate, underperformer_rate, generality, channels_positive, high_concentration, robustness.

- [x] **Step 1:** Unit tests for generality + concentration (no DB)
- [x] **Step 2:** Implement patterns.py
- [x] **Step 3:** Pass unit tests

---

### Task 2: API + schemas + integration

**Endpoints:**
- `GET /api/market/patterns?board=frameworks` → board payload
- `GET /api/market/patterns/evidence?board=&label=` → evidence rows

- [x] **Step 1:** Schemas
- [x] **Step 2:** Routes
- [x] **Step 3:** Integration: two workspaces isolation; board returns rows on fixture

---

### Task 3: Frontend Patterns tab

- Enable Patterns tab
- Sub-nav: Frameworks | Titles | Thumbs | Title↔Thumb
- Table of patterns + baseline row
- Click row → evidence panel/table (links to `/videos/{id}`, Frameworks/Thumbnails with channel)

- [x] **Step 1:** api.ts
- [x] **Step 2:** UI
- [x] **Step 3:** Smoke on wrightechsolutions workspace

---

### Task 4: README

Mark Phase 6B done in status table.

---

## Self-review vs 6B spec

| Spec | Task |
|---|---|
| Four boards | 1–3 |
| Generality + small-n badge | 1, 3 |
| Evidence ≤50 | 1–3 |
| No LLM / no opportunity | all |
| Workspace isolation | 2 |
