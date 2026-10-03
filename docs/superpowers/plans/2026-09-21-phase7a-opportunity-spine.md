# Phase 7A Opportunity Spine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Spec: `docs/superpowers/specs/2026-09-21-phase7-opportunity-engine-design.md` (7A only).

**Goal:** Ship Opportunities nav + leaderboard + detail cards: generate Gap/Opportunity candidates from Phase 6 demand themes + patterns, score Demand/Performance/Supply/Saturation/Momentum/AudienceGap/Emerging + OpportunityScore + Confidence, with evidence links — no LLM, no 7B fit scores.

**Architecture:** Recompute job reads Market demand/patterns/map/outliers; upserts `opportunity_candidates` + `opportunity_evidence` + append `opportunity_score_history`. API + `/opportunities` UI.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Next.js

## Global Constraints

- Workspace isolation on all queries
- `scoring_version = opportunity_score_v1`, `taxonomy_version = cross_channel_taxonomy_v1`
- Research suggestion copy only — not publish order
- Commits only when user asks
- Migration `015` down_revision `014_channel_market_cohorts`

## File map

| File | Responsibility |
|---|---|
| `backend/app/opportunity/constants.py` | Versions, weight profiles |
| `backend/app/opportunity/scoring.py` | Component → 0–100 + OpportunityScore + Confidence |
| `backend/app/opportunity/generate.py` | Build candidates from Market |
| `backend/app/opportunity/persist.py` | Upsert + history |
| `backend/app/models/opportunity.py` | ORM |
| `backend/alembic/versions/015_opportunity_candidates.py` | Migration |
| `backend/app/api/routes/opportunities.py` | REST |
| `backend/app/schemas/__init__.py` | DTOs |
| `backend/tests/unit/test_opportunity_scoring.py` | Formula unit tests |
| `backend/tests/integration/test_opportunities_api.py` | Workspace scope |
| `frontend/.../opportunities/page.tsx` | UI |
| `frontend/src/components/Nav.tsx` | Link |
| `frontend/src/lib/api.ts` | Client |
| `README.md` | Status |

---

### Task 1: Models + migration 015

Tables: `opportunity_candidates`, `opportunity_evidence`, `opportunity_score_history`

### Task 2: Scoring + generate + unit tests

Balanced weights locked in constants. Band → score maps documented.

### Task 3: API + integration test

`GET /api/opportunities`, `GET /api/opportunities/{id}`, `POST /api/opportunities/recompute`

### Task 4: Frontend + Nav + README

Leaderboard + detail panel; recompute button.
