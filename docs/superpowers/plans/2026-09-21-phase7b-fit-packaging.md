# Phase 7B Fit & Packaging Implementation Plan

> **For agentic workers:** Spec: `docs/superpowers/specs/2026-09-21-phase7-opportunity-engine-design.md` (7B only).

**Goal:** Add Novelty / FrameworkFit / PackagingFit / Evergreen / Timeliness to opportunity cards; fold into OpportunityScore; UI weight-profile dropdown **re-ranks from stored components without changing facts**; gap-cited differentiation notes + pushback negatives. No LLM.

**Decision locked:** Thin 7B + **re-rank-only** profiles (Approach A).

**Migration:** `016_opportunity_fit_scores` after `015_opportunity_candidates`.

## File map

| File | Change |
|---|---|
| `opportunity/constants.py` | Extend weight profiles for 7B keys |
| `opportunity/scoring.py` | Fit helpers + score_bundle 7B fields |
| `opportunity/fit.py` | Novelty / framework / packaging / evergreen / timeliness + notes |
| `opportunity/generate.py` | Populate 7B fields + pushback negatives |
| `opportunity/persist.py` | Persist new columns |
| `models/opportunity.py` + alembic `016` | Columns |
| `api/routes/opportunities.py` | List re-ranks by `weight_profile` query |
| `schemas` + frontend | New fields + profile select |
| tests | Unit fit/scoring + profile re-rank integration |

## Acceptance

1. Cards show 7B components (nullable when unknown).
2. Switching profile changes Opp rank, not Demand/Supply/etc.
3. Differentiation notes cite gaps; no “rewrite title”.
4. No LLM.
