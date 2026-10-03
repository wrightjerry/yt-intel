# Phase 8A Research + Creative Intelligence — Implementation Plan

> **For agentic workers:** Spec: `docs/superpowers/specs/2026-09-24-phase8a-research-creative-design.md`. Implement 8A only.

**Goal:** Create a ProductionProject from an OpportunityCandidate, run research (OpenAI gpt-4.1 + Phase 1–7 context + optional DataForSEO), persist sources/claims/brief/story architecture, and allow Approve for Script.

**Architecture:** New `production/` module + ORM tables + `research_project` job on existing worker. OpenAI for Phase 8 JSON only. Reuse opportunity evidence and competitor intel; do not expand Discovery.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Next.js, OpenAI API, existing Postgres worker

## Global Constraints

- Workspace isolation on all queries
- OpenAI model: `gpt-4.1` via `OPENAI_PRODUCTION_MODEL`
- Evidence → claim → script_usable; no invented facts
- No ElevenLabs / Remotion / FFmpeg / upload in 8A
- Commits only when user asks
- Migration `019` revises `018_discovery_candidates`

## File map

| File | Responsibility |
|---|---|
| `backend/app/models/production.py` | ORM |
| `backend/alembic/versions/019_production_8a.py` | Migration |
| `backend/app/production/openai_client.py` | OpenAI JSON completer |
| `backend/app/production/constants.py` | Prompt versions, statuses |
| `backend/app/production/context.py` | Pack Phase 1–7 context |
| `backend/app/production/research.py` | External + internal sources |
| `backend/app/production/claims.py` | Claim extract/normalize |
| `backend/app/production/creative.py` | Brief + story architecture |
| `backend/app/production/pipeline.py` | Job handler + enqueue |
| `backend/app/api/routes/production.py` | REST |
| `backend/app/jobs/worker.py` | Dispatch `research_project` |
| `frontend/.../production/*` | List + detail UI |
| `frontend/.../intelligence/opportunities` | Create Video Project CTA |

---

### Task 1: Models + migration + OpenAI client

- [x] Create production models
- [x] Alembic 019
- [x] OpenAI client + config already has production model
- [x] Unit test: OpenAI missing key raises; sanitize claim script_usable rule

### Task 2: Research pipeline + worker job

- [x] Context pack from opportunity
- [x] Persist sources/claims/brief
- [x] `research_project` job

### Task 3: API + integration tests

- [x] CRUD-ish endpoints + approve-script
- [x] Workspace isolation tests

### Task 4: Frontend

- [x] `/production` list
- [x] `/production/[id]` detail with Run Research + Approve
- [x] Opportunities CTA

### Task 5: Verify

- [x] Unit + integration tests pass
- [x] App imports with production routes
