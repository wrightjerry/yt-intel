# Phase 6C Demand + Map Implementation Plan

> Spec: `docs/superpowers/specs/2026-09-21-phase6-market-intelligence-design.md` (6C only).

**Goal:** Market → Demand (cross-channel themes) + Map (component matrix, no opportunity scores). No LLM. No Phase 7 ranking.

**Architecture:** Align existing `comment_clusters` across workspace channels by centroid cosine (≥0.82) with title Jaccard fallback (≥0.5). Map rows = demand themes + 6B framework patterns with Demand/Supply/Performance/Momentum/Saturation bands.

## Locked decisions

- Demand families: `request` | `question` | `missing` (themes); `pushback` listed separately
- Match within family only; threshold `COSINE_THRESHOLD` (0.82); Jaccard ≥ 0.5 fallback when embedding missing
- Hybrid v1: per channel, take top **40** clusters by score per family (keeps O(n²) tractable on 10-channel research set)
- Theme generality: reuse 6B `classify_generality` with `n=comment_count_sum`, `channel_count`
- Map: no opportunity CTA; bands High/Med/Low/Unknown/Rising/Flat
- Snapshots: **skip** (live compute)
- Commits only when asked

## File map

| File | Responsibility |
|---|---|
| `backend/app/market/demand_themes.py` | Theme alignment + evidence |
| `backend/app/market/map_board.py` | Component matrix |
| `backend/app/api/routes/market.py` | Routes |
| `backend/app/schemas/__init__.py` | DTOs |
| `backend/tests/unit/test_market_demand_themes.py` | Cosine/Jaccard merge helpers |
| `backend/tests/integration/test_market_demand_api.py` | Workspace isolation |
| `frontend/.../market/page.tsx` | Demand + Map tabs |
| `frontend/src/lib/api.ts` | Client |
| `README.md` | 6C status |

---

### Task 1: Demand themes engine + unit tests

- Cluster centroid = mean of member embeddings
- Union-find merge within family
- Canonical title = highest-score member cluster title
- Output themes + pushback list

### Task 2: Map board

- Demand themes → Demand band from comment_count_sum tertiles
- Supply = 90d long-form title token overlap with theme title
- Performance / Momentum from matched videos' rel-perf
- Saturation heuristic
- Also append top framework patterns as rows (Supply from pattern n_recent; Demand unknown or from breakout)

### Task 3: API

- `GET /api/market/demand` → themes + pushback
- `GET /api/market/demand/themes/{theme_id}` → contributing clusters (+ channel titles)
- `GET /api/market/map` → matrix rows

### Task 4: UI + README

Enable Demand + Map tabs; evidence panel; association copy.
