# Phase 4A Content Spine Implementation Plan

> **For agentic workers:** Implement task-by-task. Spec: `docs/superpowers/specs/2026-09-05-phase4a-content-spine-design.md`

**Goal:** Frameworks Analyze tab + `analyze_content` jobs that chunk transcripts and record `content_analysis_runs` without LLM.

**Architecture:** Mirror comment Collect: eligibility → enqueue (cap 30) → worker → hash-skip or chunk+upsert run. UI at `/frameworks`.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Next.js, Postgres

## Global Constraints

- No LLM in 4A; provider=`internal`
- Never overwrite transcript/video fact columns
- analysis_version=`content_v1`, prompt_version=`spine_v1`
- One current run per `(video_id, analysis_version)`

---

### Task 1: Unit — hash, chunks, eligibility
### Task 2: Models + migration 007
### Task 3: Pipeline + worker
### Task 4: API
### Task 5: Frontend
### Task 6: Integration test + alembic upgrade
