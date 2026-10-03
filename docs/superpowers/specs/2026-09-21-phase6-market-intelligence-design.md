# Phase 6 — Cross-Channel Market Intelligence (hybrid design)

Date: 2026-09-21  
Status: **complete** (hybrid 6A–6C shipped) — Phase 7 only when asked  
Parent: Phases 1–5 complete (hybrid) · Approach: **6A market spine → 6B pattern boards → 6C demand + map**  
Scope: Workspace-local market research across ingested competitors — **not** global YouTube, **not** opportunity ranking (Phase 7).

## Goal

Answer:

> **Which patterns are strong across multiple creators in this workspace, which are channel-specific, where are smaller channels breaking out first, and what supply/demand signals are rising or crowded — with evidence, not vibes?**

Using **Phase 1 channel-relative performance** only. Never claim CTR, impressions, or causation. Never say “make this video next.”

## Context (codebase reality)

| Already built (reuse) | Not built (Phase 6 adds) |
|---|---|
| Per-channel facts + `relative_performance` / buckets | Workspace-level Market nav + APIs |
| Frameworks archetypes, titles formulas, thumb menus | Unified analytical video join (query layer) |
| Within-channel cohort boards (4C / 5C) | Cross-channel pattern boards + robustness |
| Channel-scoped demand clusters (3C) | Cross-channel demand aggregation |
| Workspace isolation (private channel copies) | `channel_cohort` tags + `taxonomy_version` |

**Cross-channel** means: all non-archived channels in the **current workspace**. Multi-tenant data is never mixed.

**Evidence base for design:** 10 spine-ready channels in the primary research workspace (full Competitors → Transcripts → Audience → Frameworks → Thumbnails).

---

## Locked product decisions (whole phase)

| Decision | Choice |
|---|---|
| Scope | Hybrid thin — gates 1–6 only; not master list 6.1–6.57 |
| Slice order | **6A** spine + outlier radar → **6B** pattern boards → **6C** demand + white-space map |
| Nav | New **Market** → `/market` (sibling of Frameworks / Thumbnails) |
| Tabs | **Overview** \| **Outliers** \| **Patterns** \| **Demand** \| **Map** (enable as slices ship) |
| Performance | Always `video_performance_metrics` with `reference_group=all_longform` + current `calculation_version` |
| Population default | Long-form videos with a performance row; pattern boards further require structured and/or analyzed as specified |
| Persistence | Prefer **query views / SQL joins** over a heavy new fact warehouse; allow thin config tables (`channel_cohorts`, optional `market_snapshots`) |
| Taxonomy version | `cross_channel_taxonomy_v1` stamped on all market payloads |
| Topic (hybrid v1) | **Deferred as first-class board** until a dedicated topic extract exists; Patterns board ships on framework / title / thumb / title↔thumb first. Optional later 6B+ topic slice. |
| Channel cohorts | Configurable tags: `market_leader` \| `emerging_challenger` \| `control` — stored per `(workspace_id, channel_id)`, editable, not hard-coded to creator names |
| Opportunity language | **Forbidden** in Phase 6 UI/API copy |
| LLM spend in 6A–6C | **None required** — deterministic aggregates only |

## Hard rules

- Association ≠ causation; copy must say “associated with,” not “causes.”
- Show `n` and `channel_count` on every market aggregate; empty → muted empty state (null rates, not fake zeros).
- Small-sample guard: default hide or badge patterns with `n < 10` **or** `channel_count < 3` (configurable).
- Classify generality: `channel_specific` \| `multi_channel` \| `insufficient_evidence` (definitions below).
- Evidence drill always reaches channel → video → underlying Phase 2–5 artifacts where present.
- Workspace isolation: every query filters `channels.workspace_id`.

### Generality labels

| Label | Rule (hybrid v1) |
|---|---|
| `insufficient_evidence` | `n < 10` or `channel_count < 3` |
| `channel_specific` | Positive association on **1** channel only (among channels with enough within-channel n), or ≥70% of breakout mass from one channel |
| `multi_channel` | Positive within-channel association on **≥3** channels (or breakouts from ≥3 channels for radar patterns) |

“Positive association” for a categorical feature = breakout column rate or median rel-perf for that feature exceeds the workspace baseline by a documented margin (exact thresholds in implementation plan; start simple: median rel-perf for feature videos > overall median, and breakout_rate > workspace breakout_rate).

---

# 6A — Market spine + Outlier Radar

## Goal

Create the Market surface and the unified video analytical record (as a **read model / query**, not necessarily a new physical table). Ship Overview + Outliers.

## Unified video record (logical schema)

Each row is one long-form video in the workspace:

```text
workspace_id
channel_id, channel_title, channel_cohort
video_id, youtube_video_id, title, published_at, duration_seconds

relative_performance, percentile_rank, performance_bucket
age_bucket, age_bucket_relative_performance
subscriber_ratio, views_per_day, view_count

# Phase 4 (nullable if not structured)
content_archetype, hook devices (optional summary), title_formula, title_alignment

# Phase 5 (nullable if not analyzed)
thumb_archetype, thumb_layout, thumb_emotion, title_thumb_relationship
face_present, logo_present, numbers_present, text_density, overlap_score

# Presence flags
has_transcript_good, is_structured, is_thumb_analyzed, has_comment_collection

taxonomy_version = cross_channel_taxonomy_v1
```

**Join rules:**

- Perf: latest `video_performance_metrics` for `all_longform` + current `calculation_version`.
- Structure: current structured summary for current framework prompt/model (same eligibility as Frameworks Structure).
- Thumb: completed analysis for current stored asset hash + current thumb prompt/model.
- Missing children → null fields; video still appears on Outliers if perf exists.

## Channel cohort config

Table (thin): `channel_market_cohorts`

| Column | Notes |
|---|---|
| workspace_id | FK |
| channel_id | FK |
| cohort | `market_leader` \| `emerging_challenger` \| `control` |
| updated_at | |

Default on first Market open: leave unset → UI treats as `unassigned` (filterable). Seed suggestions may be documented in README; **not** auto-labeled from subscriber count without user confirm (subscriber count is noisy / hidden).

## Overview tab

Workspace summary cards (deterministic counts):

- Channels analyzed / with structure / with thumb analysis  
- Long-form videos / with perf / recent (e.g. 90d)  
- Recent breakouts count (`performance_bucket` in outlier set)  
- Taxonomy + calculation versions shown in mono footer  

No opportunity copy.

## Outliers tab (Breakout Radar)

Table of videos sorted by `relative_performance` desc (secondary: `published_at` desc).

**Columns:** title, channel, cohort, published, rel perf, bucket, content archetype (if any), thumb archetype (if any), title formula (if any).

**Filters:**

- Date range (published_at)  
- Channel cohort  
- Channel multi-select  
- Min relative performance (default e.g. 2.0×)  
- Has structure / has thumb analysis  
- Duration band (optional)  

**Small-channel emphasis (hybrid):** optional toggle “Prefer emerging” = filter `channel_cohort=emerging_challenger` OR sort boost — not a separate magic score in 6A.

**Velocity:** use existing `views_per_day` as a display column only. Full Day-N snapshot curves → deferred.

## API (sketch)

- `GET /api/market/overview`
- `GET /api/market/videos` — paginated unified rows + filters  
- `GET /api/market/outliers` — convenience sorted view (or same as videos with sort)  
- `GET/PUT /api/market/channel-cohorts`

All workspace-scoped via auth context.

## Explicitly out of 6A

Pattern boards, demand aggregation, topic taxonomy, market snapshots, alerts, opportunity scores.

## 6A acceptance

1. Market nav + Overview shows workspace counts matching DB.  
2. Outliers list uses relative performance across ≥3 channels.  
3. Unified row exposes Phase 4/5 fields when present, null otherwise.  
4. Channel cohort tags persist and filter Outliers.  
5. No new LLM calls.  
6. Cross-workspace leakage tests still pass.

---

# 6B — Pattern boards (framework / title / thumb)

## Goal

Market-wide Breakout-style aggregates for packaging dimensions that **already share closed menus**, plus generality labels.

## Boards (Patterns tab)

Sub-views or stacked sections:

1. **Content frameworks** — `content_archetype` (Phase 4)  
2. **Title formulas** — `title_formula` (Phase 4D)  
3. **Thumbnail archetypes** — `primary_archetype` (Phase 5)  
4. **Title↔thumb relationship** — `title_thumb_relationship`  

Optional later (same tab, same machinery): thumb layout, content hook device — only if UI stays scannable.

## Population

| Board | Requires |
|---|---|
| Frameworks | `is_structured` |
| Titles | `is_structured` (formula is deterministic from title; still gate with structure for alignment consistency with 4D) **or** all long-form with title — **lock: all long-form with perf** for formula-only metrics; show alignment only when structured |
| Thumb archetypes / title↔thumb | `is_thumb_analyzed` |

## Metrics per pattern row

```text
label
n
channel_count
median_relative_performance
breakout_rate          # share in OUTLIER_BUCKETS
underperformer_rate    # share in UNDER_BUCKETS
generality             # insufficient_evidence | channel_specific | multi_channel
channels_positive      # count of channels where within-channel median(feature) > within-channel median(all)
```

Compare to workspace baseline row (all eligible videos) for context.

## Robustness (hybrid)

Simple composite display (not a black-box ML score):

```text
robustness_hint = f(channel_count, n, channels_positive)
```

Show the components; optional 0–100 later. Do not invent confidence intervals in hybrid v1.

## Evidence

Click a pattern → evidence table of matching videos (cap 50) with channel, rel perf, deep-link to Frameworks Structure / Thumbnails Inspect where possible (`?channel=&tab=&video=`).

## Concentration flag

If one channel accounts for ≥50% of `n` for a pattern → badge **High channel concentration**.

## Explicitly out of 6B

- First-class Topic × Framework matrix (needs topic taxonomy)  
- Association-rule mining (support/confidence/lift)  
- Formal significance tests / CIs  
- Pattern propagation timelines / leader-lag charts  

## 6B acceptance

1. Four pattern boards return real aggregates on the 10-channel workspace.  
2. Small-n / few-channel patterns are badged or hidden per guards.  
3. Evidence lists match filters and show multiple channels when multi_channel.  
4. No LLM. No opportunity wording.

---

# 6C — Cross-channel demand + white-space map

## Goal

Lift Phase 3 demand from single-channel silos into workspace market signals, and expose a **component map** Phase 7 will score later.

## Demand tab

### Approach (hybrid)

**Deterministic cross-channel alignment of existing clusters** — no new Voyage pass required for v1:

1. Load scored clusters (`request`, `question`, `missing`) for all workspace channels.  
2. Match clusters across channels by **embedding centroid cosine** (reuse stored member embeddings or cluster representative) **or** by normalized title token Jaccard if embedding join is too heavy — **lock: prefer embedding similarity ≥ 0.82** (same threshold as 3C) between cluster representative texts; fallback Jaccard ≥ 0.5 on titles if embedding unavailable.  
3. Emit **market demand themes**:

```text
theme_id
family
title (canonical = highest-score cluster title)
channel_count
comment_count_sum
video_count_sum
like_sum
cluster_ids[]
generality
```

Pushback family listed separately (not mixed into demand score), same as 3C.

### Evidence

Open theme → list contributing channel clusters → comments (reuse existing demand detail endpoints where possible).

## Map tab (white-space preparation)

Rows = market demand themes **and/or** pattern labels from 6B (start with demand themes + framework patterns to avoid empty topic grid).

Columns (components only — **not** opportunity score):

| Column | Definition (hybrid) |
|---|---|
| Demand | Theme score / comment volume band (High/Med/Low from tertiles) |
| Supply | Recent long-form upload count touching theme (90d) — heuristic via title token overlap with theme title until topic extract exists |
| Performance | Median rel-perf of matched videos if n≥ threshold else Unknown |
| Momentum | Recent (90d) median vs older median when both available else Unknown |
| Saturation | Rising supply + flat/falling breakout rate → Rising / Flat / Unknown |

UI copy: “Market map components — not recommendations.”

## Optional thin snapshots

`market_snapshots` weekly JSON blob of overview counts + top patterns — **optional in 6C**; skip if schedule cost is high. Deferred OK if Overview is live-computed.

## Explicitly out of 6C

- Opportunity ranking / 0–100 scores  
- “Make this next”  
- Production difficulty / channel fit scoring  
- Alerts  

## 6C acceptance

1. Demand themes span ≥3 channels for at least some themes on the research workspace.  
2. Map shows components without opportunity CTA.  
3. Evidence drills to Phase 3 comments.  
4. No Phase 7 scoring engine.

---

# Frontend — Market

**Route:** `/market`  
**Nav label:** Market  

| Tab | Slice | Notes |
|---|---|---|
| Overview | 6A | Counts + versions |
| Outliers | 6A | Radar table |
| Patterns | 6B | Sub-nav: Frameworks / Titles / Thumbs / Title↔Thumb |
| Demand | 6C | Themes + evidence |
| Map | 6C | Component matrix |

Association helper line on every tab (same tone as Thumbnails Cohorts).

---

# Statistical / copy guardrails (all slices)

- Always show `n`, `channel_count`.  
- Prefer **median** relative performance.  
- Never present YouTube Analytics fields.  
- Prefer “associated with higher channel-relative performance in this sample.”  
- `insufficient_evidence` is a first-class UI state.

---

# Phase 6 completion gate

Declare hybrid Phase 6 complete when:

> **1.** Videos from different workspace channels can be listed and filtered through one consistent unified record + `taxonomy_version`.  
> **2.** The system distinguishes channel-specific vs multi-channel packaging patterns (framework / title / thumb / relationship).  
> **3.** Outlier radar surfaces high relative-performance videos across channels (including emerging cohort filter).  
> **4.** Demand themes aggregate across channels with evidence.  
> **5.** Map exposes demand/supply/performance/momentum components without opportunity ranking.  
> **6.** Every market claim drills to channels → videos → prior-phase evidence.

## Deferred (not blockers for Phase 7 design start)

- Shared topic hierarchy + Topic × Framework boards  
- Snapshot Day-N velocity curves  
- Pattern propagation / leader-lag timelines  
- Association-rule mining  
- Formal CIs / fixed-effects models  
- Evergreen durability  
- Alerts  
- Cross-workspace / global market (violates product isolation)

## Implementation order

1. Spec approved → **plan for 6A only** first  
2. 6A ship + sign-off → plan + ship 6B  
3. 6B sign-off → plan + ship 6C  
4. Hybrid gate checklist → Phase 6 done; Phase 7 only when asked  

## Design self-review

- No TBD for core 6A–6C behavior; topic explicitly deferred with rationale.  
- Workspace isolation respected.  
- Reuses Phase 1 buckets and 4/5 closed menus — no taxonomy fork.  
- Opportunity engine stays Phase 7 (`docs/opportunity-scoring.md`).  
- Scope fits three sequential plans, not one mega-PR.
