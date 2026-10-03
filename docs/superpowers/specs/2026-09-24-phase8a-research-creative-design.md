# Phase 8A — Research + Creative Intelligence

Date: 2026-09-24  
Status: **approved** — implement 8A only; then separate 8B design  
Parent: Phases 1–7 + Discovery V1 complete  
LLM for Phase 8: **OpenAI `gpt-4.1`** (Claude remains for existing Phases 3–5 only)  
Scope: First production slice only. **No** script, voice, Remotion, FFmpeg, ElevenLabs, or YouTube upload in 8A.

## Goal

Turn one selected `OpportunityCandidate` into an approved creative foundation for a video:

```text
OpportunityCandidate
        ↓
Create Video Project
        ↓
Research (this opportunity only)
        ↓
Source Library + Claim Ledger
        ↓
Competitor / Gap Analysis (from Phases 1–7)
        ↓
Creative Brief + Story Architecture
        ↓
[Approve for Script]  →  unlocks 8B later
```

**Hard rule:**

> Evidence → Claim → (later) Script.  
> Never invent a factual claim and search for evidence afterward.

Unsupported / disputed claims are stored but **not script-usable**.

---

## Non-goals (explicit)

| Out of 8A | Belongs in |
|---|---|
| Full script / titles / thumbnails | 8B |
| ElevenLabs / TTS / audio sync | 8C |
| Image gen / Remotion / FFmpeg / final MP4 | 8C–8D |
| YouTube OAuth upload / analytics | 8E |
| New Discovery providers | Never in Phase 8 |
| Celery / Redis | Never |

---

## Context (codebase reality)

| Already exists | 8A adds |
|---|---|
| `OpportunityCandidate` + evidence + watchlist | `ProductionProject` linked to opportunity |
| Discovery candidates feeding Phase 7 | Project-scoped research (not continuous discovery) |
| Postgres `ingestion_jobs` + worker | Job(s): `research_project` (and maybe light follow-ups) |
| `ClaudeClient` for classify/structure/thumbs | **`OpenAIClient`** for Phase 8 JSON completions |
| Voyage embeddings | Optional claim/dossier embedding later; not required for 8A MVP |
| DataForSEO (news/trends) | Optional **project research search** via existing DataForSEO when configured |
| `/production` placeholder UI | Real list + project detail with stage gate |
| Workspace isolation / ProviderRun patterns | Same patterns for production rows + LLM cost |

Frontend already has Production mode in `Nav` and `frontend/src/app/(app)/production/page.tsx`.

---

## Alignment with Phases 1–7 (required inputs)

Phase 8A does **not** replace Intelligence. It **consumes** it.

When a project is created from an `OpportunityCandidate`, research MUST load and use workspace evidence already produced by Phases 1–7 (+ Discovery):

| Phase | What 8A reuses |
|---|---|
| **1** | Tracked competitor channels/videos, titles, performance metrics |
| **2** | Transcripts / segments for competitor coverage + originality baseline |
| **3** | Comment demand themes, audience asks, missing-info / pushback |
| **4** | Framework / structure patterns (hooks, archetypes, chapter shapes as *strategy*, not to copy) |
| **5** | Thumbnail/packaging patterns as competitive packaging context |
| **6** | Market demand/supply/performance/map bands for the opportunity |
| **7** | Opportunity title, angle, gap_kinds, scores, evidence cards, differentiation notes |
| **Discovery** | External YouTube / DataForSEO sources already linked to the opportunity when present |

**Flow of truth:**

```text
Phases 1–7 + Discovery  =  what the market/audience already show
        +
Fresh project research  =  facts needed to tell THIS story
        ↓
Sources + Claims + Brief + Story Architecture
```

Competitor analysis in 8A is primarily synthesized from **this workspace’s** transcripts, themes, and patterns — not a second Discovery crawl. External web/news (DataForSEO) is only to fill factual gaps for the selected opportunity.

---

## Locked product decisions

| Decision | Choice |
|---|---|
| Entry point | From Opportunities detail (or Production list): **Create Video Project** |
| One opportunity → many projects? | Allowed (re-runs / alternate angles), but UI defaults to one active draft per opportunity |
| Research universe | Selected opportunity topic/angle/entities, grounded in Phase 1–7 evidence first |
| LLM | OpenAI — **`gpt-4.1`** via `OPENAI_PRODUCTION_MODEL` (fallback `OPENAI_MODEL`) |
| Web research | Prefer DataForSEO SERP/News when credentials exist; if missing, still run using Phase 1–7 + opportunity evidence and flag thin external research |
| Claim statuses | `verified` \| `supported_inference` \| `disputed` \| `unsupported` \| `outdated` |
| Script gate | Claim must be `verified` or `supported_inference` and `script_usable=true` |
| Competitor analysis | Deterministic + LLM synthesis from **existing** workspace transcripts/themes/patterns — not scraping new competitor scripts |
| Story architecture | Chapters / beats only — **not** full narration |
| Approval | Human **Approve for Script** sets project to `approved_for_script` |
| Storage in 8A | Text/JSON in Postgres only (excerpts capped). No object storage yet |
| Commits | Only when user asks |

---

## Data model (minimal)

### `production_projects`

```text
id
workspace_id
opportunity_candidate_id   FK → opportunity_candidates
title_snapshot             copy of opportunity title at create time
status                     draft | researching | research_ready | approved_for_script | archived
current_stage              8a | 8b | … (8a only for now)
research_status            pending | running | completed | failed
creative_brief_json        nullable until generated
story_architecture_json    nullable until generated
competitor_analysis_json   nullable
research_gaps_json         nullable
original_angle_text        nullable
prompt_versions_json       { research_v1, claims_v1, brief_v1, … }
error                      nullable
created_at / updated_at
```

Unique optional soft rule: at most one `draft|researching|research_ready` per `(workspace_id, opportunity_candidate_id)` unless user forces a new project.

### `production_sources`

```text
id
workspace_id
project_id
canonical_url
title
publisher
author
published_at
retrieved_at
source_type          primary | official | journalism | academic | government | community | internal | other
source_quality       primary | high_quality_secondary | secondary | community | unknown
excerpt              capped text
notes
raw_metadata_json
content_hash
created_at
```

Unique: `(project_id, content_hash)` or `(project_id, canonical_url)` where URL present.

### `production_claims`

```text
id
workspace_id
project_id
claim_text
claim_type           fact | mechanism | statistic | definition | timeline | other
status               verified | supported_inference | disputed | unsupported | outdated
confidence           0–100 nullable
script_usable        bool
evidence_json        [{ source_id, excerpt, note }]
contradicting_json   [{ source_id, excerpt, note }]
sort_order
created_at / updated_at
```

### Optional thin table (only if needed)

`production_research_runs` — job provenance / cost / model / prompt_version per research pass.  
Otherwise store run summary on `production_projects` + `provider_runs` / `api_usage`-style patterns.

**Do not** create storyboard, script, asset, or timeline tables in 8A.

---

## Pipeline

### 1. Create project

`POST /api/production/projects`  
Body: `{ opportunity_id }`  
Validates workspace ownership of opportunity. Creates project in `draft` / `research_status=pending`.

### 2. Run research job

`POST /api/production/projects/{id}/research` → enqueue `research_project`.

Worker steps (idempotent where practical):

1. Load opportunity + evidence + related Phase 1–7 context (demand themes, patterns, transcripts excerpts, discovery evidence when linked)  
2. Collect **internal** sources first (opportunity evidence, discovery URLs, competitor title/transcript snippets relevant to the angle)  
3. If DataForSEO (or configured search) available: fetch a **small** set of external results for remaining factual gaps  
4. Normalize into `production_sources` (dedupe by URL/hash); tag `source_type=internal` vs external  
5. OpenAI (`gpt-4.1`): extract candidate claims **only from provided source text** (prompt versioned)  
6. Persist claims with evidence links; mark `script_usable` only for verified / supported_inference with ≥1 supporting source  
7. OpenAI + deterministic helpers: competitor coverage / gaps from Phase 1–7 artifacts  
8. OpenAI: creative brief + story architecture JSON (schemas closed/versioned)  
9. Set `research_status=completed`, `status=research_ready`

Partial failure: keep sources/claims already saved; set `failed` with error; allow retry.

### 3. Human review + approve

UI shows dossier, sources, claims (filter script-usable), analysis, brief, chapters.  
`POST .../approve-script` → `status=approved_for_script` (blocks if research not completed).

Edits in 8A MVP: reject claim (`script_usable=false`), re-run research. Inline claim editing can be 8A.1 if time.

---

## OpenAI usage

New module: `backend/app/production/openai_client.py` (or `services/openai/`) mirroring Claude client patterns:

- `complete_json(system, user, model) → (text, usage)`
- Require `OPENAI_API_KEY`; clear error if missing
- Default model: **`gpt-4.1`** from `settings.openai_production_model` (fallback `openai_model`)
- Store model + prompt_version on project/run
- Cost estimate optional via ProviderRun-like row

Prompt versions (examples):

```text
production_research_extract_v1
production_claims_v1
production_competitor_gap_v1
production_creative_brief_v1
production_story_architecture_v1
```

Claude continues to power existing comment classify / framework / thumbnail flows. Phase 8 does not call Claude.
---

## Jobs

| Job type | Purpose |
|---|---|
| `research_project` | Full 8A research pipeline for one `project_id` |

Reuse worker dispatch, workspace caps, reclaim patterns.  
`input_ref` = project id. Provider field e.g. `production`.

---

## API (workspace-scoped)

```text
GET    /api/production/projects
POST   /api/production/projects
GET    /api/production/projects/{id}
POST   /api/production/projects/{id}/research
GET    /api/production/projects/{id}/sources
GET    /api/production/projects/{id}/claims
POST   /api/production/projects/{id}/claims/{claim_id}/disable   # script_usable=false
POST   /api/production/projects/{id}/approve-script
```

All filter `workspace_id`.

---

## UI

| Route | Purpose |
|---|---|
| `/production` | List projects + empty state; link from Opportunities “Create Video Project” |
| `/production/[id]` | Stage rail (8A active; 8B–8E locked/grey); Research / Claims / Brief / Architecture tabs; Run Research; Approve for Script |

Follow existing ink/amber Production mode conventions. No dashboard clutter.

Opportunities detail: button **Create Video Project** when opportunity exists.

---

## Credentials for 8A

| Required | Notes |
|---|---|
| `OPENAI_API_KEY` | Phase 8 LLM |
| `OPENAI_MODEL` / `OPENAI_PRODUCTION_MODEL` | **`gpt-4.1`** (production research quality) |
| Existing DB / auth / YouTube / Voyage | Already in system |

| Optional | Notes |
|---|---|
| DataForSEO | Richer external web/news for project research |

**Not needed yet:** ElevenLabs, R2/S3, image gen, YouTube OAuth.

---

## Acceptance tests (8A)

1. Create project from opportunity in workspace A; workspace B cannot see it.  
2. Research job loads Phase 1–7 context for the opportunity (evidence / related themes or transcripts when present).  
3. Research completes with ≥1 sources when external search available OR completes with internal-only sources + thin-research flag when not.  
4. Claims without supporting sources cannot be `script_usable=true`.  
5. Creative brief + story architecture JSON present after success.  
6. Approve for Script blocked until research completed.  
7. Approve for Script sets `approved_for_script`.  
8. Existing Phase 1–7 + Discovery tests still pass.  
9. Missing `OPENAI_API_KEY` → clear 400 on research enqueue, app still starts.

---

## Later stages (reference only — do not build in 8A)

| Stage | What generates what |
|---|---|
| 8B | OpenAI (`gpt-4.1`) → full script + titles + thumb concepts from approved claims |
| 8C | ElevenLabs (or chosen TTS) → audio + timestamps; Remotion/images → visuals |
| 8D | Remotion + FFmpeg → synced timeline, captions, QC, final MP4 |
| 8E | YouTube OAuth → private upload |

---

## Implementation order

1. Models + Alembic migration  
2. OpenAI client + config (`gpt-4.1`)  
3. Research pipeline + job + API (Phase 1–7 context pack first)  
4. Production UI list/detail + Opportunities CTA  
5. Tests + short docs update  

Stop when 8A acceptance passes. Then write a separate 8B design.

---

## Open questions (defaults if unanswered)

| Question | Default |
|---|---|
| OpenAI model for 8A | **`gpt-4.1`** (`OPENAI_PRODUCTION_MODEL`) |
| External search | DataForSEO when configured; else Phase 1–7 internal-only + warning |
| TTS later | Decide at 8C (ElevenLabs recommended) |
