# Manual Topic → Production Entry

Date: 2026-10-25  
Status: **approved — implemented on `feat/manual-topic-production-entry`**  
Parent: Phase 8A–8C production pipeline  
Related: [Phase 8A research + creative](2026-09-24-phase8a-research-creative-design.md)

## Goal

Add a **second, additive** entry into Production so a user can supply a topic directly and still run the normal production pipeline (research → claims → brief → architecture → approve for script → script → voice).

```text
Existing (unchanged):
  OpportunityCandidate → Create Video Project → 8A research → …

New (parallel):
  User title + angle → New from topic → ProductionProject → deeper 8A research → …
```

Same project workspace afterward: Overview, Sources, Claims, Brief, Architecture, then Approve for Script, then 8B/8C.

**Hard rule (unchanged):**

> Evidence → Claim → Script.  
> Never invent factual claims and search for evidence afterward.

---

## Motivation

- Opportunity suggestions from channel ingest are often a poor fit for the user’s intended niche or idea.
- Production today **requires** an `OpportunityCandidate`; there is no way to type a topic and run 8A.
- Users who already know the video idea should not be blocked by Phase 7 quality.

This feature does **not** replace opportunity-based production and does **not** solve niche topic *generation* (that is a separate future “Topic Studio” / better opportunities effort).

---

## Non-goals

| Out of scope | Notes |
|---|---|
| Replacing or changing opportunity → Create Video Project | Must keep working as today |
| Niche topic ideation / “lots of topics for a field” | Future feature (Approach 3 / problem B) |
| “Include my tracked channels” toggle on manual research | Deferred; default is topic-relevant only |
| Decoupling `opportunity_candidate_id` (nullable FK) | Deferred; use manual Opportunity shim |
| New Discovery providers or Celery | Use existing DataForSEO + YouTube client + job worker |
| Changing 8B script or 8C voice contracts | Same gates and models |

---

## Decisions (locked in discussion)

| Decision | Choice |
|---|---|
| Problem to solve first | Manual topic → production (not niche generator) |
| User input | **Title + short angle** (angle optional but recommended in UI) |
| Architecture | **Approach 1** — thin manual `OpportunityCandidate` shim + existing `ProductionProject` FK |
| Relationship to current path | **Additive** only |
| Competitor landscape (manual) | **Topic search** (YouTube), not tracked-channel titles by default |
| Research depth (manual) | **Deeper** than single news-on-title: multi-query news + organic + YouTube competitors |

---

## Context (codebase reality)

| Already exists | This feature adds |
|---|---|
| `POST /api/production/projects` with `opportunity_id` | `POST /api/production/projects/from-topic` |
| `create_project` + `pack_opportunity_context` | `create_project_from_topic` + manual context / research branch |
| `research_project` job: internal sources + one DataForSEO news query + workspace competitor titles | Manual branch: multi-query news + organic + YouTube competitor titles; **skip** workspace titles by default |
| DataForSEO `google_news` / `google_organic` | Used more aggressively for manual |
| Discovery `discover_external_youtube` (search.list) | Reused for topic-relevant competitor titles |
| `/production` list + `[id]` workspace | “New from topic” entry + Manual badge |
| Claim Ledger / freshness / approve-for-script | Unchanged |

---

## User flow

1. User opens **Production** list.
2. Clicks **New from topic**.
3. Enters **Title** (required) and **Angle** (optional textarea; UI copy encourages filling it).
4. Submits → API creates manual opportunity + production project → redirects to `/production/{id}`.
5. User clicks **Run Research** (same control as opportunity projects).
6. Worker runs **manual research pack** (see below).
7. User reviews Overview / Sources / Claims / Brief / Architecture.
8. **Approve for Script** → 8B → 8C as today.

Empty state copy on Production list: create from an opportunity **or** start from a topic.

---

## Data model

### Manual Opportunity shim

Create an `OpportunityCandidate` with:

| Field | Value |
|---|---|
| `primary_source_kind` | `"manual"` |
| `primary_source_ref` | `"manual:{opportunity_id}"` — generate opportunity `id` first, then set ref to that id (create opportunity before project) |
| `title` | User title (trimmed) |
| `angle_text` | User angle or `null` |
| `canonical_key` | Hash of normalized title (+ angle snippet) per workspace — unique among manuals; on unique violation append short suffix and retry |
| Scores / evidence | Empty / null defaults; `evidence_n = 0` |
| `taxonomy_version` / `scoring_version` | Constants e.g. `manual-v1` |
| `calculated_at` | `now()` |
| `gap_kinds` / notes | `[]` unless we later copy angle into differentiation notes |

**Opportunities UI:** exclude rows where `primary_source_kind = "manual"` from default ranked opportunity lists (or show a clear Manual badge and do not mix into scored ranking). Manual rows exist only so Production’s FK and existing create helpers stay valid.

### ProductionProject

- Still requires `opportunity_candidate_id` (no migration to nullable).
- `title_snapshot` = user title.
- `metadata_json` must include at least:

```json
{
  "entry": "manual",
  "manual_angle": "<angle or empty string>"
}
```

Research and UI detect manual via `metadata_json.entry == "manual"` **or** linked opportunity `primary_source_kind == "manual"` (prefer both set consistently).

---

## Research behavior

### Branching

In `research_project` (and context packing):

- If project is **manual** → use manual pack + deeper gather.
- Else → **existing** opportunity path unchanged.

### Manual context pack

```text
{
  opportunity: { title, angle_text, primary_source_kind: "manual", … empty scores },
  evidence: [],
  discovery: [],
  recent_competitor_titles: [],   // not from tracked channels
  topic_competitor_titles: [...], // filled after YouTube search step
  channel_count: 0,
  entry: "manual",
  search_queries: [...]           // derived queries used this run
}
```

Internal “opportunity context” source still stores title + angle as a primary steering note (same pattern as today’s opportunity pack excerpt), but without fabricated Phase 7 evidence.

### Query derivation

Before external fetch, derive **3–5** search queries from title + angle:

1. Prefer a small LLM JSON call (OpenAI production model) with a fixed prompt version id, e.g. `manual_query_plan_v1`.
2. Fallback if LLM fails: deterministic templates — raw title; title + key angle phrase; `"{title} statistics"`; `"{title} psychology"` or similar from angle keywords.

Cap total external calls per research run (see limits below).

### Source gathering (manual)

Order:

1. **Internal steering source** — title + angle JSON excerpt (`source_type=internal`).
2. **External news** — DataForSEO `google_news` per query (depth capped).
3. **External organic** — DataForSEO `google_organic` per query (depth capped); store as journalism / web secondary with URL + snippet.
4. **Topic competitors** — YouTube `search.list` via existing discovery helper / client for 1–2 primary queries; store titles (and optional video URLs in metadata) as a competitor-landscape source (`raw_metadata_json.kind = "topic_competitor_titles"`). Do **not** add discovered channels as tracked competitors.
5. Deduplicate by existing content-hash / URL rules.

**Do not** call `_workspace_channels` / recent video titles for manual runs by default.

### Downstream stages (shared)

Claims extraction, freshness revalidation, competitor/gap LLM, creative brief, story architecture — same functions as today, but competitor/gap prompts for manual must use `topic_competitor_titles` (and external source titles) instead of workspace competitor titles.

### Thin research

If DataForSEO and/or YouTube are unavailable:

- Complete research with whatever sources exist.
- Set `thin_external_research: true` and progress warnings (existing pattern).
- Manual projects should surface a stronger UI warning: research quality depends on external search.

### Suggested limits (v1)

| Resource | Cap (starting point) |
|---|---|
| Derived queries | 5 max |
| News items total | reuse / slightly raise `MAX_EXTERNAL_NEWS` across queries (document exact number in plan) |
| Organic items total | similar hard cap |
| YouTube results | reuse discovery per-query max; 1–2 queries |

Exact numbers belong in the implementation plan; design requirement is **multi-query news + organic + topic YouTube**, not a single news call on title only.

---

## API

### `POST /api/production/projects/from-topic`

Auth / workspace same as other production routes.

Request:

```json
{
  "title": "string (required, trimmed, minimum 8 characters)",
  "angle": "string | null (optional, trimmed; empty string stored as null)"
}
```

Response: same project out shape as create-from-opportunity (`ProductionProjectOut`).

Errors:

- 400 validation (missing/short title)
- Create itself must **not** require OpenAI or DataForSEO
- Existing job-cap checks apply on **research** enqueue, not on create

### Unchanged

- `POST /api/production/projects` `{ opportunity_id }`
- `POST .../research`, progress, claims, approve-script, script, voice

Optional: `GET /production/status` may later expose whether DataForSEO/YouTube are configured for manual depth; not required for MVP if thin-research warnings exist.

---

## Frontend

| Surface | Change |
|---|---|
| `/production` list | Button **New from topic**; modal or small form (title + angle); Manual badge on list rows when `entry=manual` |
| Empty state | Mention both entry paths |
| `/production/[id]` | Badge **Manual topic**; otherwise same tabs/actions |
| Opportunities pages | Hide or segregate `primary_source_kind=manual` from scored lists |

Copy: angle field helper text — e.g. “Steer research (audience, must-cover, must-avoid).”

---

## Error handling

| Case | Behavior |
|---|---|
| Duplicate canonical_key | Retry with suffix; do not fail create silently |
| External provider partial failure | Log warning, continue other providers, mark thin if needed |
| Zero sources beyond steering note | Allow complete with failed/thin flags; block Approve for Script if freshness/script_usable gates fail (existing rules) |
| YouTube quota / missing key | Skip topic competitors; warn in progress |

---

## Testing

- Unit: query derivation fallback; manual vs opportunity branch detection; competitor titles not pulled from workspace for manual.
- Integration: `from-topic` creates opportunity kind `manual` + project metadata; research job with mocked DataForSEO/YouTube populates multiple source types; opportunity path regression (workspace titles still used).
- UI: create form validation; badge; empty state.

---

## Success criteria

1. User can create a production project from title (+ angle) without picking a Phase 7 opportunity.
2. Opportunity → Create Video Project path behaves exactly as before.
3. Manual Run Research uses multi-query external sources and topic YouTube competitors, not tracked-channel titles.
4. After research_ready + gates, Approve for Script → 8B → 8C works the same as opportunity-sourced projects.
5. Manual opportunities do not pollute default opportunity rankings.

---

## Future (explicitly later)

- Niche Topic Studio / better field-niched opportunity generation.
- Optional “also use tracked channels” for in-niche manual topics.
- Nullable `opportunity_candidate_id` if we want to drop the shim.
- Richer brief fields (audience, must-cover) beyond angle textarea.
