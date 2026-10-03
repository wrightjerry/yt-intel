# Phase 8B Script + Packaging — Implementation Plan

> **For agentic workers:** Spec: `docs/superpowers/specs/2026-09-24-phase8b-script-packaging-design.md`.

**Goal:** Generate versioned script revisions (beats + titles + thumbs) from approved 8A projects and allow Approve Script.

**Architecture:** Extend production module with `generate_script` job, `ProductionScriptRevision`, OpenAI gpt-4.1 JSON generation, API + Production UI tabs.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Next.js, OpenAI (existing client)

## Global Constraints

- Workspace isolation; OpenAI gpt-4.1; claim grounding rule B; no TTS/Remotion/upload; commits only if user asks

## File map

| File | Responsibility |
|---|---|
| `models/production.py` + `020_*.py` | Revision table + project columns |
| `production/constants.py` | Statuses / prompt versions |
| `production/script.py` | Generate / normalize / approve / patch |
| `api/routes/production.py` | Script endpoints |
| `jobs/worker.py` | Dispatch generate_script |
| `frontend/.../production/[id]` | 8B UI |
| tests | Unit normalize + integration API |

### Tasks

- [ ] Models + migration 020
- [ ] Script pipeline + worker
- [ ] API + tests
- [ ] Frontend
- [ ] Verify
