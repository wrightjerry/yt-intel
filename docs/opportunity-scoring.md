# Opportunity scoring

**Status:** Phase 7C implemented — families + watchlist + append-only history.  
`scoring_version = opportunity_score_v1b`.  
Design: [`docs/superpowers/specs/2026-09-21-phase7-opportunity-engine-design.md`](superpowers/specs/2026-09-21-phase7-opportunity-engine-design.md).

## Contract (hybrid)

```
OpportunityScore =
  Demand
  + Performance
  + Audience Gap
  + Momentum (if available)
  + Emerging Signal (if cohorts tagged)
  + Novelty / FrameworkFit / PackagingFit / Timeliness / Evergreen (7B, if available)
  − Supply
  − Saturation Risk
```

Each component is stored separately and transformed to 0–100 with a documented `scoring_version`.  
**ConfidenceScore is separate** from OpportunityScore.

Weight profiles: `balanced` (default), `whitespace`, `growth` — see `backend/app/opportunity/constants.py`.

**Profile switching re-ranks from stored components** — it does not change Demand/Supply/etc. facts.  
**Recompute** rebuilds candidates + components from Market.

The model may **explain** components; it may not invent the numbers.

Evidence rows (`opportunity_evidence`) must point at video IDs, comment cluster IDs, demand theme IDs, pattern refs, or metric summaries. An opportunity without evidence is invalid.

Differentiation notes cite gaps (under-covered asks, format gaps) — never “rewrite competitor title X.”

This is a **research suggestion**, not a recommendation to publish.

## API

- `GET /api/opportunities?weight_profile=&include_family_members=&watched_only=` — ranked list (re-ranks in memory; primaries by default)
- `GET /api/opportunities/{id}?weight_profile=` — detail + evidence + history + family members
- `PUT /api/opportunities/{id}/watch` — `{ "watched": true|false }`
- `POST /api/opportunities/recompute` — upsert from Market (stable ids, append history)
- `GET /api/opportunities/map?weight_profile=` — demand×supply points (primaries)
