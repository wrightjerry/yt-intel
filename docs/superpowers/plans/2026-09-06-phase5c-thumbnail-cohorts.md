# Phase 5C Thumbnail Cohorts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Spec: `docs/superpowers/specs/2026-09-06-phase5-thumbnail-intelligence-design.md` (5C only).

**Goal:** Ship Thumbnails → Cohorts board: Breakout / Normal / Under comparison of visual rates + title↔thumb patterns from existing analyses. No new LLM, no new tables.

**Architecture:** Mirror Frameworks Titles board (`titles_board.py` + `TitlesPanel`). Reuse `cohort_key_for_bucket` / `median` / `mode_with_share`. Population = long-form + current stored asset + completed analysis for current prompt/model. Jaccard title↔visible_text for overlap.

**Tech Stack:** FastAPI, SQLAlchemy, Next.js, Postgres

## Global Constraints

- No Anthropic calls; deterministic only
- Empty cohort `n=0` → null rates (not fake zeros)
- Buckets same as 4C; board only (no Compare)
- Commits only when the user asks

## File map

| File | Responsibility |
|---|---|
| `backend/app/thumbnails/cohorts.py` | `token_overlap`, `summarize_thumb_cohort`, `build_thumbnails_board` |
| `backend/tests/unit/test_thumbnail_cohorts.py` | Overlap + summarize |
| `backend/app/schemas/__init__.py` | Out models |
| `backend/app/api/routes/thumbnails.py` | `GET .../thumbnails/cohorts` |
| `frontend/src/lib/api.ts` | Types + client |
| `frontend/src/app/thumbnails/CohortsPanel.tsx` | Board + evidence with images |
| `frontend/src/app/thumbnails/page.tsx` | Enable Cohorts tab |

## Tasks

### Task 1: Board helpers + unit tests
### Task 2: API + schemas
### Task 3: Frontend CohortsPanel
### Task 4: Spot-check Willie/Sketch + README

(Implement per Titles/4C patterns; metrics from spec table.)
