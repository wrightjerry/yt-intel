# Phase 7C Families & Workflow Implementation Plan

> Spec: `docs/superpowers/specs/2026-09-21-phase7-opportunity-engine-design.md` (7C only).

**Goal:** Near-duplicate collapse into families; upsert recompute with **append-only** score history; watchlist; UI filters. **No LLM** in this thin ship (optional explain deferred).

**Locked decisions**
- Family = title Jaccard ≥ 0.55 union-find; primary = highest Opp then Conf
- List defaults to primary-only; `include_family_members=true` shows all
- Upsert by `canonical_key` (stable ids) → history appends; evidence replaced
- Watchlist by `opportunity_id` (stable via upsert)
- LLM explain: deferred

**Migration:** `017_opp_families_watch` after `016`

## Acceptance
1. Near-duplicates share `family_id`; one primary
2. Second recompute appends history for same key
3. Watch persists across recompute (same id)
4. No LLM
