# Phase 8A Claim Freshness Gate — Implementation Plan

> **For agentic workers:** Implement task-by-task. Checkboxes track progress.

**Goal:** Ensure Phase 8A claims (and time-sensitive research assertions) are revalidated for correctness/currency before they can drive 8B scripts. `VERIFIED ≠ CURRENT`.

**Architecture:** Classify each claim’s freshness class → run authoritative revalidation (OpenAI pass over claim+evidence; mark stale/supersede with versioned replacement) → store report on project → block Approve-for-Script / script-usable when time-sensitive claims are `unchecked` or `stale`. Manual “Revalidate Claims” job for re-runs. Do not change the 8B writer model in this task.

**Tech Stack:** FastAPI, SQLAlchemy/Postgres JSONB, existing OpenAI production client, Next.js production UI.

## Global Constraints

- Do not wipe research to fix one claim — supersede with version trail.
- Historical claims: `not_applicable` freshness, no live recheck required.
- Writer model stays gpt-4.1 for this workstream.
- Credit-card project is the regression target.

---

### Tasks

- [x] Migration 024 + claim freshness columns + project `freshness_report_json`
- [x] Classify + revalidate module
- [x] Hook after 8A claim extraction; job + API + UI
- [x] Gate approve-for-script / script_usable
- [x] Unit tests + run revalidate on credit-card project
