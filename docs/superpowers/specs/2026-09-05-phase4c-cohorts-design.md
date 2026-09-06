# Phase 4C — Cohorts (design)

Date: 2026-09-05  
Status: approved  
Parent: Phase 4 hybrid UI · after 4B structure extraction  
Mockup refs: `docs/phase4-mockups/phase4-v3-cohort-board.png` (board + evidence); Structure compare is new (not in hybrid-locked mockup)

## Goal

Turn per-video structure into **channel-level cohort patterns** and a **two-video compare**.

4C answers:

- *How do breakout / normal / underperformer structures differ on this channel?*
- *How do video A and video B differ (fingerprint, archetype, hook, timing)?*

4C does **not** answer titles, opportunity language, or cross-channel frameworks.

## Locked product decisions

| Decision | Choice |
|---|---|
| Primary UI | Frameworks → **Cohorts** tab (enable; remove “soon”) |
| Modes | **Board** (default) · **Compare** (Video A vs Video B) |
| Cohort buckets | Same as Structure filters: Breakout = `strong`∪`major_outlier`∪`breakout`; Normal = `normal`; Under = `underperformer`∪`severe_underperformer` |
| Population | Eligible long-form + **structured** only (need structure summary for current extractor) |
| Compute | **Deterministic aggregates** from existing 4B rows — **no new LLM** |
| Persistence | **No new tables** — read `content_structure_*` + `video_performance_metrics` |
| Evidence | Click a board metric → table of matching videos in that cohort |
| Compare | Pick two structured videos → side-by-side fingerprint, archetype, hook devices, timing, cost |

### Explicitly out of 4C

- Research density / stats-per-minute (mockup leftover; not produced in 4B)
- Audience chips / Phase 3 demand on Cohorts
- Titles tab (4D)
- Opportunity / “what you should make” copy
- Cross-channel cohort board
- Cohort-vs-cohort dedicated compare mode (board already contrasts three columns)
- New Anthropic calls or prompt versions

## Board metrics (per cohort column)

For each of Breakout / Normal / Under:

| Metric | Definition |
|---|---|
| `n` | Count of structured videos in cohort |
| `median_hook_seconds` | Median of `(hook.end_seconds − hook.start_seconds)` for videos with a hook section |
| `top_archetype` | Mode of `archetype`; also `top_archetype_share` = count/n |
| `top_hook_device` | Mode across devices on hook sections; also share among videos that have ≥1 hook device |
| `median_first_stake_start` | Median of summary `first_stake_start` where non-null (optional display if n_timing > 0) |

Empty cohort (`n=0`): show “No structured videos” — do not invent zeros that look like data.

## Evidence drill-down

When user selects a focus (e.g. Breakout · top archetype `hidden_mechanics`):

- Table rows: title, relative_performance, performance_bucket, hook_seconds, archetype, hook_devices (joined), video_id
- Default sort: relative_performance desc for Breakout/Normal; asc for Under
- Cap display at 25 with “Showing k of n” (full list available via same API limit param)
- Row click → optional deep-link `?tab=structure&video=<id>` (nice-to-have; at least show id for Structure navigation)

## Compare mode

- Two selectors (searchable list of structured videos on channel): Video A, Video B
- Each pane: title, rel perf, fingerprint strip (reuse Structure colors/roles), archetype + short rationale, hook devices, timing block, model · cost
- If A or B missing structure: muted empty state for that pane
- URL optional: `?tab=cohorts&mode=compare&a=<id>&b=<id>`

## API

### `GET /api/channels/{channel_id}/frameworks/cohorts`

Returns board payload:

```json
{
  "channel_id": "...",
  "prompt_version": "framework_extractor_v1",
  "cohorts": {
    "breakout": { "n": 12, "median_hook_seconds": 28.0, "top_archetype": "ladder", "top_archetype_share": 0.42, "top_hook_device": "pov_scenario", "top_hook_device_share": 0.55, "median_first_stake_start": 12.0, "videos": [ /* lightweight rows for evidence */ ] },
    "normal": { "...": "..." },
    "under": { "...": "..." }
  }
}
```

Each video row (enough for evidence without a second round-trip for MVP):

- `id`, `title`, `relative_performance`, `performance_bucket`, `hook_seconds`, `archetype`, `hook_devices[]`, `first_stake_start`

Optional query later: `cohort=breakout&focus=archetype` — MVP can filter client-side from `videos[]`.

### Compare

Reuse existing:

- `GET /api/channels/{id}/frameworks/structure/{video_id}` × 2  
- List of structured candidates: reuse `GET .../frameworks/structure` or videos list filtered to `structure_status=structured`

## UI layout

```
Cohorts
  [ Board | Compare ]

Board:
  ┌─────────┬─────────┬─────────┐
  │Breakout │ Normal  │ Under   │
  │ n, metrics...     │         │
  └─────────┴─────────┴─────────┘
  Evidence | why <metric> in <cohort>
  [table]

Compare:
  [Select A ▼]     [Select B ▼]
  fingerprint A    fingerprint B
  archetype…       archetype…
```

Overflow: `min-w-0`, `break-words`, scrollable tables (same hardening as Structure).

## Empty / partial states

- Channel with 0 structured → CTA: run Extract structure on Analyze
- Only one cohort populated → still show three columns; empty ones muted
- Compare with one side empty → allow selecting first video; second pane placeholder

## Testing

- Unit: median, mode/share, cohort bucket membership, empty cohort
- Integration: seed structured videos across buckets → cohorts endpoint shape + counts
- Manual: Willie + Sketchinance Board shows differing top archetypes; Compare two ladders vs pov_regret

## Success criteria

1. Cohorts tab live (not “soon”)
2. Board metrics match SQL/manual spot check for Willie
3. Evidence table lists only videos in that cohort matching focus
4. Compare renders A/B without overflow at 120% zoom
5. No new LLM spend; no new migrations

## Handoff

After 4C → **4D Titles** (formula / alignment). Do not start Phase 5 opportunity engine unless asked.
