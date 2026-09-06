# Phase 4D — Titles (design)

Date: 2026-09-05  
Status: design approved — awaiting user review of this file  
Parent: Phase 4 hybrid UI · after 4C cohorts  
Pattern twin: `docs/superpowers/specs/2026-09-05-phase4c-cohorts-design.md`

## Goal

Turn structured videos’ **titles** into **channel-level packaging patterns** and thin **formula↔archetype alignment**.

4D answers:

- *What title formulas do breakout / normal / underperformer videos use on this channel?*
- *Does the title formula match the extracted structure archetype?*

4D does **not** rewrite titles, suggest new titles, score opportunities, or analyze thumbnails.

## Locked product decisions

| Decision | Choice |
|---|---|
| Primary UI | Frameworks → **Titles** tab (enable; remove “soon”) |
| Layout | **Board only** (Breakout / Normal / Under) — no Compare mode |
| Cohort buckets | Same as 4C: Breakout = `strong`∪`major_outlier`∪`breakout`; Normal = `normal`; Under = `underperformer`∪`severe_underperformer` |
| Population | Eligible long-form + **structured** only (need archetype for alignment) |
| Compute | **Deterministic** formula classifier + aggregates — **no new LLM** |
| Persistence | **No new tables** — read `videos.title`, structure summary, `video_performance_metrics` |
| Alignment | Fixed formula↔archetype map → `aligned` \| `mismatch` \| `unknown` |
| Version stamp | `formula_version` = `title_formula_v1` (classifier + map, not a prompt) |

### Explicitly out of 4D

- LLM title labeling or rewrite / “better title” suggestions
- Thumbnails (Phase 5)
- Opportunity / gap copy (Phase 6–7)
- Cross-channel title board
- Titles Compare A/B mode
- New Anthropic calls, prompt versions, or Alembic migrations
- Enlarging Phase 1 heuristic columns as a substitute for formula taxonomy

## Formula taxonomy (`title_formula_v1`)

Closed set. Classify each title with **first-match** rules. **Match order is normative** (do not reorder without bumping `formula_version`):

1. `every_level` — case-insensitive `every level of` **or** `every level`
2. `pov_i` — title starts with word-boundary `I`, `I've`, `I'm`, or `My`
3. `how_to` — `how to` / `the way to` / `ways to` (**before** `question`, so “How to …” is not labeled `question`)
4. `number_list` — leading digit **or** `\d+\s+(things|ways|levels|types|steps|reasons|secrets)`
5. `exposed_warning` — title-scoped lexicon: exposed, warning, scandal, scam, fraud, truth about, dark side, collapse
6. `vs_contrast` — ` vs ` / ` versus ` / ` vs.`
7. `currency_stakes` — Phase 1 currency/magnitude heuristic (`$€£¥`, k/m/b, million/billion)
8. `question` — contains `?` **or** leading who/what/why/how/when/where/is/are/can/should/will
9. `other` — no prior rule matched

Implementation lives in one module (e.g. `app/content/title_formulas.py`) with unit tests for each formula + order fixtures (especially `how_to` vs `question`). Phase 1 `app/metrics/titles.py` may be **reused** for currency/question signals but must not replace the closed formula label.

## Alignment map

Given `(formula, archetype)`:

| Formula | Aligned archetypes |
|---|---|
| `every_level` | `ladder` |
| `pov_i` | `pov_regret`, `origin_story` |
| `exposed_warning` | `warning`, `hidden_mechanics` |
| `how_to` | `playbook` |
| `number_list` | `ladder`, `playbook`, `case_breakdown` |
| `currency_stakes` | `hidden_mechanics`, `case_breakdown`, `warning` |
| `question` | `myth_bust`, `hidden_mechanics` |
| `vs_contrast` | `myth_bust`, `case_breakdown` |
| `other` | _(none — always `unknown`)_ |

Rules:

- If formula is `other` → `unknown`
- Else if archetype ∈ aligned set → `aligned`
- Else → `mismatch`
- Missing archetype → `unknown`

No soft scores. No title↔hook text similarity in 4D.

## Board metrics (per cohort column)

For each of Breakout / Normal / Under:

| Metric | Definition |
|---|---|
| `n` | Count of structured videos in cohort |
| `top_formula` | Mode of classified formula |
| `top_formula_share` | count(top_formula) / n |
| `alignment_rate` | count(alignment == `aligned`) / n |
| `mismatch_n` | count(alignment == `mismatch`) |
| `median_title_words` | Median word count of titles in cohort |
| `question_rate` | Share where formula == `question` **or** Phase 1 question heuristic is true |

Empty cohort (`n=0`): show “No structured videos” — do not invent zero rates that look like data.

**Board insight (optional polish, same spirit as 4C):** highlight strongest Breakout-vs-Under signal among (a) different `top_formula`, (b) largest `|alignment_rate` delta|.

## Evidence drill-down

When user selects a focus (e.g. Breakout · top formula `every_level`, or Breakout · mismatches):

- Table rows: `title`, `formula`, `archetype`, `alignment`, `relative_performance`, `performance_bucket`, `video_id`
- Default sort: relative_performance desc for Breakout/Normal; asc for Under
- Cap display at 25 with “Showing k of n”
- Optional deep-link to Structure: `?tab=structure&video=<id>` (nice-to-have)

## API

### `GET /api/channels/{channel_id}/frameworks/titles`

Returns board payload:

```json
{
  "channel_id": "...",
  "formula_version": "title_formula_v1",
  "cohorts": {
    "breakout": {
      "n": 12,
      "top_formula": "every_level",
      "top_formula_share": 0.5,
      "alignment_rate": 0.75,
      "mismatch_n": 2,
      "median_title_words": 9.0,
      "question_rate": 0.08,
      "videos": [ /* lightweight rows for evidence */ ]
    },
    "normal": { "...": "..." },
    "under": { "...": "..." }
  }
}
```

Each video row:

- `id`, `title`, `relative_performance`, `performance_bucket`
- `formula`, `alignment`, `archetype`
- `title_word_count` (optional convenience)
- `has_question` (optional boolean from heuristic)

MVP filters evidence client-side from `videos[]` (same as 4C).

Reuse cohort membership helpers from `app/content/cohorts.py` (or shared module) — do not fork bucket logic.

## UI layout

```
Titles
  ┌─────────┬─────────┬─────────┐
  │Breakout │ Normal  │ Under   │
  │ n, top formula, alignment…  │
  └─────────┴─────────┴─────────┘
  Evidence | why <focus> in <cohort>
  [table]
```

- Enable Titles tab on Frameworks; remove “unlocks in 4D” placeholder
- New `TitlesPanel.tsx` (mirror Cohorts board + evidence; **no** Board|Compare toggle)
- Overflow: `min-w-0`, `break-words`, scrollable tables

## Empty / partial states

- Channel with 0 structured → CTA: run Extract structure on Analyze
- Only one cohort populated → three columns; empty ones muted
- All `other` formulas → still show mode `other`; alignment mostly `unknown` (honest)

## Testing

- Unit: formula first-match order; each formula fixture title; alignment map cases; median/mode/share; empty cohort
- Integration: seed structured videos across buckets with known titles → titles endpoint shape + counts
- Manual: Willie — many `every_level` ↔ `ladder` → `aligned`; Sketchinance — different top formula / alignment mix vs Willie

## Success criteria

1. Titles tab live (not “soon”)
2. Board metrics match spot check for Willie formulas
3. Alignment tags match the map for sampled videos
4. Evidence table lists only videos in that cohort matching focus
5. No new LLM spend; no new migrations
6. No overflow regressions at 120% zoom on the Titles board

## Handoff

After 4D sign-off → **Phase 4 complete**. Do **not** start Phase 5 thumbnails or the opportunity engine unless asked.
