# Phase 4B — Structure extraction (design)

Date: 2026-09-05  
Status: approved  
Parent: Phase 4 hybrid UI · after 4A content spine  
Mockup refs: `docs/phase4-mockups/phase4-hybrid-locked.png` (Structure pane; research/audience **out** of 4B); companion HTML under `.superpowers/brainstorm/` (gitignored)

## Goal

Turn 4A chunk runs into **per-video structure** with evidence, and ship Frameworks → **Structure** (Hybrid 3-pane).

4B answers: *What is the section timeline, how does the hook work, what archetype is this?*  
4B does **not** answer cohort compare, titles, or opportunity language.

Analogy: Phase 3B classified comments; 4B labels video structure.

## Locked product decisions

| Decision | Choice |
|---|---|
| Depth | Thin — sections, hook devices, archetype, timing from sections |
| Structure layout | **Hybrid A** — left video list · center fingerprint + section detail · right archetype + timing |
| Taxonomy size | **Tight** (closed menus below) |
| Trigger | **Re-use Analyze** — same Analyze / Analyze 15; version bump runs LLM |
| LLM shape | **One Anthropic call per video** over all chunks (not per-chunk) |
| Model default | Same Haiku-class stack as comment classify (`ANTHROPIC_MODEL` / dedicated `ANTHROPIC_FRAMEWORK_MODEL` if set) |

### Explicitly out of 4B

- Research density / stats-per-minute panel  
- Phase 3 audience chips on Structure  
- Cohorts board, Titles tab, cross-channel frameworks  
- Open-ended archetype invention  
- Opportunity / “what you should make” copy  

## Eligibility & statuses

Eligibility unchanged from 4A (long-form + excellent/good/usable transcript).

**Analyze table / coverage (UI language):**

| UI status | Meaning |
|---|---|
| `missing` | Eligible but no run |
| `chunks_ready` | Spine run exists (`prompt_version=spine_v1` or structured extract absent) |
| `structured` | Structure summary exists for current `framework_extractor_v1` + model |
| `pending` / `running` / `failed` | Job / run in flight or error |

**DB:** keep `content_analysis_runs.status` in `{pending, running, completed, failed}`.  
**Structured** is derived: completed run + row in `content_structure_summaries` for current prompt/model (or equivalent flag on run). Do not overload “completed” in the UI.

Willie today: 32 `chunks_ready` → re-Analyze under extractor prompt → up to 32 `structured`.

## Tight taxonomies (`framework_extractor_v1`)

Self-check vs Willie: many “Every Level…” titles map cleanly to `ladder`; POV titles to `pov_regret`; reveal/bank-incentive pieces to `hidden_mechanics` / `warning`. Chunk load ~2–4 chunks/video, worst ~7.5k token_estimate — one call per video is safe.

**Section roles** (ordered; fingerprint segments):  
`hook` · `context` · `body` · `conflict` · `reveal` · `close` · `other`  

(Note: earlier draft had `setup`; dropped as overlapping `context`.)

**Hook devices** (0–3 on the hook section primarily):  
`contradiction` · `question` · `pattern_interrupt` · `financial_stakes` · `personal_story` · `countdown` · `bold_claim` · `pov_scenario`

**Archetypes** (exactly one per video):  
`ladder` · `hidden_mechanics` · `myth_bust` · `pov_regret` · `case_breakdown` · `playbook` · `warning` · `origin_story`

Reject / remap unknown labels to `other` (sections) or nearest allowed archetype; never persist free-form menu keys.

## Data model (derived only)

Never write structure fields onto `videos` / `transcripts` fact columns.

### Existing (4A)

- `content_analysis_runs` — bump `prompt_version` to `framework_extractor_v1` when LLM succeeds; set `model`, tokens, `cost_usd`  
- `content_analysis_chunks` — reuse; rebuild only if hash/transcript changed  

### New

**`content_structure_summaries`** (1:1 with structured run)

| Column | Notes |
|---|---|
| id | UUID |
| run_id | FK `content_analysis_runs`, unique |
| video_id / channel_id | denormalized for list queries |
| archetype | enum string from menu |
| archetype_rationale | short text |
| prompt_version / model | copy from run |
| first_stake_start / first_stake_end | optional floats; derived from first hook/stakes-bearing section |
| conflict_peak_start / conflict_peak_end | optional; from `conflict` section if present |
| reveal_start / reveal_end | optional; from `reveal` |
| raw_json | optional full model JSON for debug |
| created_at / updated_at | |

**`content_structure_sections`**

| Column | Notes |
|---|---|
| id | UUID |
| run_id | FK |
| section_index | 0..n ordered |
| role | from section menu |
| start_seconds / end_seconds | |
| pct_duration | optional cached % |
| function_text | 1 sentence |
| devices | JSON array of hook-device strings (empty if none) |
| evidence_quote | short transcript excerpt |
| evidence_start / evidence_end | floats |
| created_at | |

Unique `(run_id, section_index)`. On re-extract: replace sections + summary for that run (or new run row per 4A upsert rules).

## Jobs & worker

- Job type remains **`analyze_content`**.  
- Provider: `anthropic` when extractor runs; was `internal` for spine-only.  
- Enqueue: existing Analyze selected + cohort15; cap 30.  
- Worker:

  1. Load video + transcript + segments  
  2. Ensure chunks (reuse if `source_hash` matches; else rebuild)  
  3. If structured summary exists for same hash + `framework_extractor_v1` + model → skip (`skipped_count=1`)  
  4. Else one LLM call with chunk payloads + closed menus → validate JSON → upsert run as completed + replace summary/sections + cost  
  5. One video failure does not block others  

Config:

```text
CONTENT_ANALYSIS_VERSION=content_v1
CONTENT_STRUCTURE_PROMPT_VERSION=framework_extractor_v1
ANTHROPIC_FRAMEWORK_MODEL=   # optional override; else ANTHROPIC_MODEL
```

## API

Keep 4A routes; extend payloads:

- `GET .../frameworks/coverage` — add `structured`, `chunks_ready` (and keep `analyzed` as structured-or-chunks for back-compat **or** redefine `analyzed` = structured only — **lock: `analyzed` means structured; `chunks_ready` separate**)  
- `GET .../frameworks/videos` — analysis_status uses UI statuses above; include `archetype` when present; `cost_usd`  
- `GET .../frameworks/structure?video_id=` — summary + sections + video meta + relative perf (Structure tab)  
- `GET .../frameworks/structure/videos` — list for left pane (id, title, rel perf, bucket, structure status, archetype)  
- `POST .../frameworks/analyze` — unchanged body; behavior runs extractor  

Clear settled jobs unchanged (analyze jobs only).

## Frontend

### Analyze tab

- Coverage strip uses new counts.  
- Same Analyze / Analyze 15 / Clear (Clear on job queue).  
- Status column: `chunks_ready` vs `structured`; show cost when structured.  
- Copy: spine-only rows invite re-Analyze for structure.

### Structure tab (unlock)

Hybrid 3-pane:

1. **Left** — cohort filter (breakout / normal / under), scrollable videos; dim `chunks_ready`; select one  
2. **Center** — title + rel perf; fingerprint bar; click segment → function, devices, evidence quote  
3. **Right** — archetype + rationale; timing markers from summary  

Empty: no structured videos yet → point user to Analyze tab.  
Video selected but only chunks_ready → “Run Analyze to extract structure.”

Cohorts / Titles remain “soon.”

## Acceptance (4B)

1. Structure tab Hybrid layout works for a channel with structured videos  
2. Re-Analyze on Willie chunks_ready enqueues jobs; worker fills summary + sections; cost & model recorded  
3. Labels only from closed menus (invalid → remapped / rejected)  
4. Hash + prompt + model skip prevents duplicate Anthropic spend  
5. Fingerprint % sum ≈ 100% (± rounding); sections time-ordered  
6. Evidence quotes non-empty for hook (and preferably each section)  
7. No writes to transcript `full_text` / comments beyond read  
8. Research / audience panels absent  
9. Unit + integration tests for parse/validate, skip, and one happy-path extract (mock Anthropic)

## Test plan

- Unit: taxonomy validation, JSON parse, section ordering, skip hash  
- Integration: spine run → extract (mock client) → summary/sections; second enqueue skips  
- Manual: Willie Analyze 15 cohort → Structure tab inspect breakout vs under  

## Follow-on

After 4B sign-off → **4C** Cohorts (winner vs loser structure compare using these fields).

## Design self-review (inline)

- No TBD placeholders for core behavior.  
- `analyzed` redefined to **structured** so coverage is not ambiguous with 4A’s “analyzed = chunks done.”  
- Dropped redundant `setup` role.  
- Scope fits one implementation plan (pipeline + migration + Structure UI).  
- Ambiguity resolved: one call/video; same job type; structured = summary presence.
