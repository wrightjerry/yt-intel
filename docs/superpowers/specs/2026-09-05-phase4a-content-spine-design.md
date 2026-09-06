# Phase 4A — Content analysis spine (design)

Date: 2026-09-05  
Status: approved and implemented (4A spine)  
Parent: Phase 4 hybrid UI (Frameworks page) · slices 4A→4B→4C→4D

## Goal

Stand up the **job + storage + Analyze UI** so content reverse-engineering can run safely.  
No hooks, sections, archetypes, or cohort charts yet — that is **4B/4C**.

Analogy: Phase 3A fetched comments; 4A enqueues and tracks analysis runs.

## Locked product shell

- New nav: **Frameworks** → `/frameworks`
- Tabs: **Analyze** (live in 4A) | Structure | Cohorts | Titles (visible, disabled until later slices)
- Channel picker (same pattern as Audience)
- Mockup: `docs/phase4-mockups/phase4a-analyze-tab.png`
- Hybrid locked overview: `docs/phase4-mockups/phase4-hybrid-locked.png`

## Eligibility

A video is eligible to analyze when all are true:

1. `content_format == long_form`
2. Transcript exists with `quality_status` in `{excellent, good, usable}`
3. No open job (`pending` / `running` / `retrying`) for that video’s analyze job

Shorts, missing transcripts, and `poor` / `failed` / `unavailable` are out of 4A scope.

## Data model (derived only)

Never write framework fields onto `videos` / `transcripts` fact columns.

### `content_analysis_runs`

One row per successful or attempted analysis identity (upsert by natural key).

| Column | Notes |
|---|---|
| id | UUID |
| video_id | FK videos |
| channel_id | FK channels (denormalized for list queries) |
| status | `pending` \| `running` \| `completed` \| `failed` |
| analysis_version | e.g. `content_v1` (spine version) |
| prompt_version | e.g. `framework_extractor_v1` when 4B prompts exist; 4A may use `spine_v1` |
| model | string; empty/null until LLM work begins |
| source_hash | hash(transcript text or segment payload + analysis_version + prompt_version + model) |
| transcript_id | FK |
| word_count | from transcript |
| duration_seconds | from video |
| chunk_count | prepared chunks |
| input_tokens / output_tokens / cost_usd | nullable in 4A if no LLM |
| error | text |
| started_at / finished_at | |
| ingestion_job_id | FK jobs |
| created_at / updated_at | |

Unique: `(video_id, analysis_version, prompt_version, model)` or hash-based unique on `source_hash` + video — prefer **one current run per (video_id, analysis_version)** with history via jobs + optional keep-last.

**4A choice (locked):** one **current** row per `(video_id, analysis_version)`. Re-run with same versions + same hash → no-op (skip). Re-run after transcript or version change → replace/update row. Job history remains on `ingestion_jobs`.

### Chunk cache (optional in 4A, recommended)

`content_analysis_chunks`: `run_id`, `chunk_index`, `start_seconds`, `end_seconds`, `text_hash`, `token_estimate`.  
Lets 4B attach extractions without re-slicing. 4A builds chunks; does not require LLM.

## Jobs

- New `ingestion_jobs.job_type`: **`analyze_content`**
- `input_ref` = `youtube_video_id` (same as transcript/classify)
- `provider` = `anthropic` when LLM used; `internal` for 4A spine-only runs
- Enqueue cap: **30** per click (match fetch/classify)
- Modes: selected video IDs; helper **Analyze 15 for cohort test** = 5 breakout/strong + 5 mid + 5 under (by relative performance among eligible), or fewer if not enough
- Active job set: pending / running / retrying blocks re-enqueue
- Settled clear: reuse comment-job pattern (`completed`/`failed` → `cleared`) for Frameworks queue only
- Stale reclaim: new `stale_analyze_seconds` (start **3600**, like classify)

### 4A worker behavior (minimal but real)

1. Load video + transcript + segments  
2. Compute `source_hash`  
3. If completed run exists with same hash + versions → mark job completed, `skipped_count=1`, no rewrite  
4. Else build time-ordered chunks from segments (target ~1500–2500 tokens / chunk, overlap small)  
5. Upsert `content_analysis_runs` as `completed` with chunk_count, word_count, duration (LLM extraction **deferred to 4B**)  
6. Record progress on job: `stage`, `chunks`, `video_id`

This makes Analyze → status **completed** visible without burning Anthropic budget in 4A.  
4B swaps step 5 for chunk LLM extract + structure tables.

## API (sketch)

- `GET /api/channels/{id}/frameworks/coverage` — eligible, analyzed, missing, pending, failed  
- `GET /api/channels/{id}/frameworks/videos` — table rows (perf + transcript quality + run status)  
- `GET /api/channels/{id}/frameworks/jobs?limit=`  
- `POST /api/channels/{id}/frameworks/analyze` — `{ video_ids?, mode: selected|cohort15, force? }`  
- `POST /api/channels/{id}/frameworks/jobs/clear` — clear settled analyze jobs  

## Frontend (4A only)

`/frameworks` page:

- Channel picker from channels list  
- Tabs: Analyze active; others disabled with mute styling  
- Coverage strip + Analyze selected + Analyze 15 + Clear  
- Table: title, relative performance, performance_bucket, transcript quality, analysis status, last run  
- Job queue (sort like Audience: running → retrying → pending → failed → completed last)

Structure / Cohorts / Titles routes or query tabs exist but show “Unlocks in 4B/4C/4D” empty state — or simply disabled buttons.

## Config

```text
CONTENT_ANALYSIS_VERSION=content_v1
# model/prompt used when 4B turns on LLM; unused for cost in 4A spine-only
ANTHROPIC_FRAMEWORK_MODEL=   # default later; not required for 4A spine
```

Reuse `ANTHROPIC_API_KEY` when 4B starts. No new provider required for 4A.

## Explicitly out of 4A

- Section / hook / archetype / device extraction  
- Research density scores  
- Title AI  
- Cohort board  
- Video deep-dive Structure panel  
- Cross-channel anything  
- Opportunity language  

## Acceptance (4A)

1. Frameworks appears in nav; Analyze tab works for a channel with excellent transcripts  
2. Eligible count matches long-form + quality gate  
3. Enqueue analyze jobs; worker completes; table shows `completed`  
4. Re-enqueue same unchanged transcript → skip (hash), no duplicate burn  
5. One video failure does not block others  
6. Clear settled removes completed/failed from queue UI  
7. No writes to transcript `full_text` / comment tables beyond read  
8. Structure/Cohorts/Titles not claiming false readiness  

## Test plan (high level)

- Unit: eligibility, source_hash stability, chunk boundaries  
- Integration: enqueue → worker → run row; hash skip; cohort15 selection sizes  
- Manual: Willie Finance Analyze 15 → 15 completed (or fewer if buckets thin)

## Follow-on

After 4A sign-off → design **4B** (narrow taxonomies + LLM extract into structure tables + Structure tab).
