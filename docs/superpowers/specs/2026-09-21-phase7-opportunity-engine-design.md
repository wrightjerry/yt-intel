# Phase 7 — Gap + Opportunity Engine (hybrid design)

Date: 2026-09-21  
Status: **approved** — implement via 7A → 7B → 7C plans  
Parent: Hybrid Phase 6 complete · Approach: **7A spine + scores → 7B fit/packaging → 7C families/workflow**  
Scope: Workspace-local opportunity candidates from Phase 1–6 evidence — **not** script writing, not publish-order automation, not a full topic taxonomy (deferred until a topic extract exists).

## Goal

Answer:

> **Given everything we know in this workspace, where are the strongest evidence-backed gaps competitors are not adequately serving — with inspectable scores, confidence, and provenance?**

Phases 1–6 answered *what is happening*. Phase 7 answers *where the underserved opportunity appears to be*. Humans still decide strategy.

**Hard rule (prominently):**

> **AI proposes and explains opportunities. Data validates and ranks them. Humans make the final strategic decision.**

Never invent factual market numbers. Never treat comments as facts. Never treat LLM prose as evidence. Never say “make this video next” as a publish mandate — opportunities are research suggestions.

---

## Context (codebase reality)

| Already built (reuse) | Phase 7 adds |
|---|---|
| Channel-relative perf + Market Outliers | `GapCandidate` / `OpportunityCandidate` entities |
| Patterns boards (framework / title / thumb / title↔thumb) + generality | Deterministic component scores (0–100) |
| Demand themes + pushback (cross-channel) | Weighted OpportunityScore + separate Confidence |
| Map bands (Demand/Supply/Performance/Momentum/Saturation) | Formalize bands → numeric scores where possible |
| Evidence drill to videos / clusters / structure / thumbs | Evidence cards + negative evidence |
| Stub `docs/opportunity-scoring.md` | Real API + Opportunities UI + persistence |

**Evidence base:** same primary research workspace (10 spine-ready channels).

**Existing contract:** `docs/opportunity-scoring.md` — superseded by this hybrid design for implementation detail; keep the spirit (component scores, evidence required, not a publish order).

---

## Locked product decisions (whole phase)

| Decision | Choice |
|---|---|
| Scope | Hybrid thin — 7A → 7B → 7C; not full master Phase 7 checklist in one ship |
| Candidate grain | **Not** Level-1 topics (AI, PE). Keys = demand theme and/or packaging pattern (+ optional angle text). Topic tree deferred |
| Scoring | Deterministic formulas from Phase 6 signals; min-max / documented transforms to 0–100 |
| Weights | Named profiles (Balanced, White-space, Growth, Evergreen-leaning); configurable, not hard-coded forever |
| Confidence | Separate from OpportunityScore |
| LLM in 7A | **None required** |
| LLM in 7B–7C | Optional **explain** and (7C) angle synthesis — never invents scores |
| Persistence | Thin tables for candidates, component scores, evidence links, score history; recompute from live Market joins allowed |
| Nav | New **Opportunities** → `/opportunities` (sibling of Market) |
| Workspace isolation | All queries filter `channels.workspace_id` |
| Opportunity language | Allowed here as *research suggestion*; never “publish this” / never claim CTR |
| Production / AI / character fit | **Deferred** (no hybrid-6 production taxonomy) — placeholders only if needed later |
| Commits | Only when user asks |

---

## Hard rules

- Low supply ≠ opportunity without demand/performance.
- High demand ≠ opportunity without competition/saturation context.
- One channel cannot dominate a “market” opportunity (reuse Phase 6 concentration / generality).
- Always show `n`, `channel_count`, component breakdown, and negative evidence when available.
- `insufficient_evidence` / low confidence is a first-class state.
- Opportunity without evidence links is invalid.
- Never overwrite historical score snapshots (append history).
- Never recommend rewriting a competitor title; differentiation must cite gaps.

### Generality / thin-sample (reuse Phase 6)

| Label | Rule |
|---|---|
| `insufficient_evidence` | Underlying pattern/theme fails Phase 6 guards (`n < 10` or `channel_count < 3` where applicable) |
| `channel_specific` | Signal concentrated on 1 channel |
| `multi_channel` | ≥3 channels contribute positively |

Confidence should drop when generality is thin/channel-specific.

---

# Gap taxonomy (hybrid v1)

Detect these gap kinds from **existing** data only:

| Gap kind | Signal source |
|---|---|
| `audience_gap` | Cross-channel demand theme (request/question) with high comment mass |
| `comment_demand_gap` | Theme with strong demand + low/moderate Map supply |
| `missing_info_gap` | Demand family `missing` themes |
| `format_gap` | Multi-channel pattern (framework/title/thumb) with strong median rel-perf but underused relative to workspace baseline |
| `angle_gap` | Demand theme title/angle poorly covered by recent long-form title token overlap (Map supply heuristic) |
| `quality_gap` | Deferred as first-class in 7A (needs clearer weak-video heuristics); may appear as negative evidence notes in 7B |
| `topic_gap` / `depth_gap` / `research_gap` / `freshness_gap` | Deferred until topic extract / deeper transcript research inventory |

Each `GapCandidate` stores: `gap_kind`, `source_kind` (`demand_theme` \| `pattern`), `source_ref`, `rationale_components` (structured JSON of metrics), `workspace_id`.

---

# OpportunityCandidate (core object)

Not a bare keyword. Hybrid v1 shape:

```text
opportunity_id
workspace_id
canonical_key          # stable hash of primary sources
title                  # human label (theme title or "pattern:label")
primary_source_kind    # demand_theme | pattern | hybrid
primary_source_ref     # theme_id or board:label
gap_kinds[]
angle_text             # optional; null in 7A unless copied from theme title

# Scores 0–100 (nullable if unknown)
demand_score
performance_score
supply_score
saturation_risk
momentum_score
audience_gap_score
emerging_signal_score  # thin in 7A: boost from emerging-cohort outliers if tagged
novelty_score          # 7B
framework_fit          # 7B
packaging_fit          # 7B
evergreen_score        # thin heuristic in 7B or null
timeliness_score       # thin from momentum in 7B

opportunity_score      # weighted combination
confidence_score       # separate
weight_profile         # e.g. balanced

generality
taxonomy_version
scoring_version
calculated_at
```

**Level 1–3 topic hierarchy:** deferred. Ranking is at **candidate** grain (closest to “Level 3 angle” when the demand theme already encodes an ask; otherwise pattern-backed format opportunities).

---

# Scoring (deterministic)

`scoring_version = opportunity_score_v1`

All component scores documented in code + this spec. Prefer workspace-relative min-max over absolute magic numbers when sample size allows; else use documented piecewise bands mapped from Phase 6 Map labels / rates.

### 7A components (required)

| Score | Inputs (hybrid) |
|---|---|
| **DemandScore** | Theme `comment_count_sum`, `channel_count`, `score_max`, family weights (request/question > missing slightly for “ask” demand; missing feeds audience/research lean) |
| **PerformanceScore** | Related videos’ median `relative_performance`, breakout_rate (from Map match or pattern row); channel_count of evidence |
| **SupplyScore** | Map `supply_n_90d` / supply band; or pattern `n` as packaging supply |
| **SaturationRisk** | Map saturation + rising supply with flat/falling breakout when available |
| **MomentumScore** | Map momentum band → numeric; else null |
| **AudienceGapScore** | Demand strength × inverse supply (normalized); missing-family themes get a boost |
| **EmergingSignalScore** | Count of ≥2× outliers on `emerging_challenger` channels touching the theme/pattern (0 if cohorts unassigned) |

### OpportunityScore (7A formula sketch)

```text
OpportunityScore =
  w_d * Demand
+ w_p * Performance
+ w_a * AudienceGap
+ w_m * Momentum          # 0 if null
+ w_e * EmergingSignal
− w_s * Supply
− w_sat * SaturationRisk
```

Default **Balanced** weights (exact floats locked in 7A plan; sum of positive weights = 1, subtractive terms scaled similarly). Other profiles rematerialize the same components with different weights — never different underlying facts.

### ConfidenceScore (separate)

```text
ConfidenceScore = f(
  evidence video/comment n,
  channel_count,
  generality,
  freshness of underlying Market calc,
  null-component penalty
)
```

High opportunity + low confidence must be displayable side by side.

### 7B additions

| Score | Inputs |
|---|---|
| **NoveltyScore** | Embedding / token distance of candidate title vs recent competitor titles in workspace (no LLM required for v1) |
| **FrameworkFit** | Best matching multi-channel framework pattern median/breakout for related videos |
| **PackagingFit** | Title formula + thumb archetype / title↔thumb rates on related breakouts |
| **EvergreenScore** | Thin: inverse timeliness of newsy tokens + historical median if enough older matched videos; else null |
| **TimelinessScore** | From momentum + recent supply growth |

ProductionDifficulty / AIProductionFit / CharacterStoryFit / ChannelFit / Familiarity / Stakes / Contradiction / HumanConsequence: **deferred** (optional null columns reserved, not scored in hybrid 7A–7C).

### Negative evidence (required on cards)

Always surface when present, e.g.:

- High/rising supply  
- High saturation risk  
- Channel concentration  
- Thin sample / low confidence  
- Pushback themes semantically near the candidate (7B+)

---

# Generation pipeline

```text
Phase 6 Demand themes
Phase 6 Pattern boards
Phase 6 Map rows
Phase 6 Outliers (+ optional emerging cohort)
        ↓
GapCandidate generator (why generated)
        ↓
OpportunityCandidate upsert (dedupe by canonical_key)
        ↓
Score components → OpportunityScore + Confidence
        ↓
Evidence links (theme clusters, pattern videos, map refs)
        ↓
API + Opportunities UI
```

**7A:** top N demand themes + top multi-channel patterns → candidates.  
**7C:** semantic dedupe/cluster near-duplicate candidates; opportunity families; score history rows.

LLM angle generator: **7C optional**, only after scores exist; angles become child candidates rescored by the same engine.

---

# Persistence (thin)

| Table | Role |
|---|---|
| `opportunity_candidates` | Current scored candidates |
| `opportunity_evidence` | Links: video_id, cluster_id, theme_id, pattern_ref, metric_summary JSON |
| `opportunity_score_history` | Append-only (opportunity_id, calculated_at, scores JSON, scoring_version, weight_profile) |
| `opportunity_watchlist` | User watch flags (7C) |

Recompute job: on-demand via API `POST /api/opportunities/recompute` (workspace-scoped); optional later cron.

Migration: next Alembic after `014_channel_market_cohorts` → `015_…`.

---

# API (sketch)

- `GET /api/opportunities` — list/rank + filters (profile, min confidence, gap_kind, generality)  
- `GET /api/opportunities/{id}` — full card + components + evidence + negatives  
- `POST /api/opportunities/recompute` — rebuild from Market  
- `GET /api/opportunities/map` — demand×supply matrix points (upgrade Market Map for opportunities)  
- `PUT /api/opportunities/{id}/watch` — 7C  

All workspace-scoped via auth context. Stamp `taxonomy_version` + `scoring_version`.

---

# Frontend

**Route:** `/opportunities`  
**Nav label:** Opportunities  

| Tab / view | Slice |
|---|---|
| Leaderboard (default) | 7A |
| Opportunity detail / evidence | 7A |
| White-space (bubble/matrix) | 7A thin / 7C polish |
| Fit & packaging | 7B |
| Families / Watchlist | 7C |

Association/disclaimer: “Research suggestions from this workspace’s evidence — not a publish order.”

---

# Slice acceptance

### 7A — Spine + scores

1. Recompute produces candidates from demand themes and/or patterns with evidence links.  
2. Leaderboard shows OpportunityScore, Confidence, Demand, Performance, Supply, Saturation, Momentum.  
3. Detail shows component breakdown + why + negative evidence.  
4. No LLM. No production-fit scores.  
5. Workspace isolation tests pass.

### 7B — Fit & packaging

1. Framework/packaging/novelty (and thin evergreen/timeliness when computable) appear on cards.  
2. Weight profiles change ranks without changing raw components.  
3. Differentiation notes cite gaps, not “rewrite title X.”

### 7C — Families & workflow

1. Near-duplicate candidates collapse under a canonical opportunity.  
2. Score history appends on recompute.  
3. Watchlist persists.  
4. Optional LLM explain layer only narrates stored evidence.

---

# Explicitly out of hybrid Phase 7 (defer)

- Full topic → subtopic → angle ontology  
- Research-gap transcript inventory / depth gap as primary engine  
- Production difficulty / AI production / character / persona fit  
- Formal franchise portfolio optimizer  
- Association-rule mining / CIs  
- Day-N evergreen durability curves  
- Alerts / notifications product  
- Script / thumbnail generation  
- Cross-workspace global opportunity market  

These may become Phase 7D+ or Phase 6 expansion — only when asked.

---

# Phase 7 → later boundary

Phase 7 stops at **ranked opportunities + evidence**.  
Later phases (if any) may handle production planning, scripts, assets — not in this design.

---

# Implementation order

1. Spec approved → **plan 7A only**  
2. 7A ship + sign-off → plan + ship 7B  
3. 7B sign-off → plan + ship 7C  
4. Hybrid gate checklist → Phase 7 done  

---

# Design self-review

- No TBD for 7A scoring inputs: all map to existing Phase 6 signals.  
- Topic hierarchy explicitly deferred with candidate grain alternative.  
- Production/AI fit deferred (not silently scored as zero).  
- Workspace isolation respected.  
- Opportunity engine stays out of Market Phase 6 copy.  
- Scope fits three sequential plans.

---

## Approval

Please review this spec and reply **approved** (or request edits).  
No plans or code until then.
