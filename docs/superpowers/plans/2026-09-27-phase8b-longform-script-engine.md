# Phase 8B Long-Form Documentary Script Engine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Plan status:** Reviewed against codebase 2026-09-27 — **proceed after applying the locked decisions below** (they are already written into this document).

**Goal:** Replace one-shot script generation with a multi-pass Phase 8B pipeline that produces evidence-backed 18–24 minute spoken scripts (default ~21 min), earned by story depth—not padding.

**Architecture:** Keep Phase 8A frozen. Split `run_generate_script_job` into sequenced LLM passes (architect → beat sheet → chapters → assemble → story/retention edits → Claude critic → claim/originality/voice passes → duration check). Persist intermediate artifacts on the revision. Writer = `settings.production_llm_model` (`OPENAI_PRODUCTION_MODEL`, default `gpt-4.1`); critic = existing `ClaudeClient` (`ANTHROPIC_*`). Duration from measured Victoria WPM × target minutes.

**Tech Stack:** FastAPI, SQLAlchemy/Postgres JSONB, OpenAI + Anthropic clients, existing `IngestionJob` worker, Next.js production UI.

**Codebase baseline (verified):**
- Current 8B is one-shot OpenAI JSON in `backend/app/production/script.py` (prompt still says ~12–16 min; credit-card output ≈ 710 words / 28 beats / 480s).
- Claim statuses (lowercase): `verified`, `supported_inference`, `disputed`, `unsupported`, `outdated`. Only `verified` + `supported_inference` are `script_usable`.
- Latest Alembic: `022_production_8d` → next migration is **`023`**.
- Regression project: `419d3f26-6a28-4160-b6f4-776766652c96` (`consumer debt and credit cards`) — 15 script-usable claims; approved rev #4 = 710 words / 28 beats / 480s.
- 8C/8D have **no** hard-coded 8-minute assumption; they consume `beats_json`. Preserve beat schema so voice/assemble need no code changes (cost/time will rise with beat count).

## Global Constraints

- Do **not** modify Phases 1–7 or Phase 8A research logic (except reading dossier/claims / existing project JSON).
- Do **not** change Phase 8C voice or 8D visuals code in this plan (except consuming final approved script). Longer scripts increase TTS/assemble cost/time without requiring code changes.
- Preserve final `beats_json` contract for 8C/8D: `id`, `chapter_id`, `chapter_title`, `narration`, `approx_seconds`, `claim_ids`, `beat_role`. Do not break `normalize_beat` consumers. Consider raising narration/`approx_seconds` clamps if chapters produce longer beats (today: narration max 4000 chars, seconds clamped 5–120).
- Channel / product voice in prompts = configurable string (`product_voice_notes` or similar). Do **not** hard-code a brand name.
- Never pad solely to hit runtime; allow `SHORTER_RUNTIME_JUSTIFIED`.
- Do not invent claims; gate factual prose on `script_usable` + claim status framing (`supported_inference` must stay framed as inference).
- Prefer replaceable model IDs via env — no locked GPT-5.6 requirement.
- **Channel Bible does not exist** in the repo. Treat as optional config stub only.
- **Originality soft-fails** when full competitor transcripts are unavailable; use `competitor_analysis_json` + competitor titles first.
- Regression: rebuild from 8A for project `419d3f26-6a28-4160-b6f4-776766652c96` — do not stretch the 710-word script.

### Locked schema decision (Task 2)

Prefer **one** JSONB column on `production_script_revisions`:

- `script_pipeline_json` — holds architect, beat sheet, chapter plan, edit/critic/claim/originality/duration reports

Do **not** add a revision field named `story_architecture_json` — that name is already used on `production_projects` (8A).

### Locked 8A relationship (Task 4)

Story Architect **consumes** existing `project.story_architecture_json` + creative brief + claims + competitor analysis as **inputs**. Its output is a *script-pass* artifact inside `script_pipeline_json`, distinct from 8A. Do not dual-write over 8A fields.

### Locked Slice A rule (Task 3)

Slice A is a **temporary** prompt/target tightening only. When Slice B merges, **delete** the one-shot writer path. No feature-flag dual writers left in the codebase.

---

## File map

| File | Responsibility |
|------|----------------|
| `backend/app/config.py` | `script_default_target_minutes`, `script_duration_min_minutes`, `script_duration_max_minutes`, `narrator_wpm`, optional `anthropic_critic_model`, optional `product_voice_notes` |
| `backend/app/production/constants.py` | Prompt version constants for each pass |
| `backend/app/production/script_pipeline.py` (new) | Multi-pass orchestration; commit `job.progress` each stage |
| `backend/app/production/script_passes/*.py` (new) | architect, beats, chapters, editors, critic, checks |
| `backend/app/production/script.py` | Enqueue + thin job entry that calls pipeline; keep approve/patch + `normalize_beat` |
| `backend/app/production/duration.py` (new) | `target_words`, estimate from WPM, duration report |
| `backend/app/models/production.py` + alembic `023_...` | Add `script_pipeline_json` on revisions |
| `backend/app/api/routes/production.py` | Extend `ScriptRevisionOut` with duration/pipeline summary fields |
| `frontend/.../production/[id]/page.tsx` | Show duration report + pass progress; keep Download Script |
| `backend/tests/unit/test_script_*.py` | Duration math, claim gating, pipeline stubs |

---

## Recommended ship order (3 slices)

### Slice A — Contract + duration (foundation)
Config, WPM→words, duration check fields, stop treating short scripts as unqualified success. One-shot prompt updated to 18–24 / depth-not-pad **temporarily**.

### Slice B — Multi-pass writer
Story Architect → Beat Sheet → Chapter Writer → Assembly → Story Edit → Retention Edit. Persist in `script_pipeline_json`. Regenerate credit-card project. **Remove** Slice A one-shot path.

### Slice C — QC loop
Claude critic → OpenAI revision → Claim map → Originality (soft-fail OK) → Voice/rhythm → Duration gate → Approve UI.

Do **not** start Slice C until Slice B produces a deeper credit-card draft you can A/B against the 710-word original.

---

### Task 1: Config + duration helpers

**Files:** `config.py`, `duration.py`, `.env.example`, unit test

- [x] Add settings (defaults):
  - `script_default_target_minutes = 21`
  - `script_duration_min_minutes = 18`
  - `script_duration_max_minutes = 24`
  - `narrator_wpm = 145` (override after measuring Victoria; voice helper today approximates ~150 WPM — align after measurement)
- [x] Implement `target_words(minutes, wpm)`, `estimate_minutes(word_count, wpm)`, `duration_report(...)`.
- [x] Unit tests for 18/21/24 min word bands.

### Task 2: Schema for pipeline artifacts

**Files:** model + migration `023_...`

- [x] Add `script_pipeline_json` JSONB (nullable or default `{}`) on `production_script_revisions`.
- [x] Do **not** name any revision column `story_architecture_json`.
- [x] Migration + model fields.
- [x] Extend API `ScriptRevisionOut` (and frontend types) so duration/pipeline summary is readable without digging into raw JSON only.

### Task 3: Slice A — temporary one-shot tighten

**Files:** `script.py` prompts only

- [x] **Superseded:** went straight to multi-pass (Slice B); one-shot writer removed from `run_generate_script_job`.

### Task 4: Story Architect pass

**Files:** `script_passes/architect.py`

- [x] Input: 8A `creative_brief_json`, `story_architecture_json`, claims, `competitor_analysis_json` / titles if present, optional `product_voice_notes`, duration range.
- [x] Output JSON (into `script_pipeline_json`): central_question, thesis, reveals, mechanism, human_story, recommended_duration_minutes + rationale.
- [x] Progress `stage=architect`; commit progress like assemble.

### Task 5: Beat sheet + chapter plan

**Files:** `script_passes/beats.py`

- [x] Allocate `estimated_seconds` budget totaling ≈ recommended duration × 60.
- [x] Each beat: id, chapter, purpose, story_function, claim_ids, viewer_question.
- [x] Group into 5–8 chapters when appropriate (~35–55 beats is guidance, not a quota).
- [x] Progress `stage=beats`.

### Task 6: Chapter writing + assembly

**Files:** `script_passes/chapters.py`

- [x] Write one chapter at a time with prior ending + next purpose + only relevant claims.
- [x] Assemble into final `beats_json` + titles/thumbs (reuse existing title/thumb shape + `normalize_*`).
- [x] Map story_function → existing `beat_role` set where needed (`hook|setup|evidence|turn|payoff|transition`).
- [x] Progress `stage=chapters` / `assemble`.

### Task 7: Story + retention editors

**Files:** `script_passes/editors.py`

- [x] Story editor returns structured issues + patched beats.
- [x] Retention editor: 30–60s intellectual progression, no fake cliffhangers.
- [x] Progress `stage=story_edit` / `retention_edit`.

### Task 8: Claude critic + OpenAI revision

**Files:** `script_passes/critic.py`, reuse `ClaudeClient`

- [x] Critic model: `ANTHROPIC_CRITIC_MODEL` → fallback `ANTHROPIC_MODEL` (today default `claude-haiku-4-5`).
- [x] Critic prompt: attack unsupported reasoning, repetition, competitor-ish phrasing, boring stretches.
- [x] If full-script critic hits timeout (Claude client timeout is 120s today), critic **chapter-wise** then merge findings.
- [x] Feed critiques to OpenAI for **targeted** rewrite only.
- [x] Progress `stage=critic` / `revise`.
- [x] Fail gracefully if Anthropic key missing: record `critic_skipped` and continue (or hard-fail only if settings require critic — prefer soft-skip with flag for v1).

### Task 9: Claim + originality + voice passes

**Files:** `script_passes/checks.py`

- [x] Map material factual statements → claim IDs; block `unsupported` / inventing bridges; frame `supported_inference` correctly; `disputed` only with attribution if ever allowed in script (default: not script_usable).
- [x] Originality: soft-fail OK — compare hooks/examples to `competitor_analysis_json` + titles; no Channel Bible dependency; no full-transcript requirement for v1.
- [x] Voice/rhythm: spoken narration for Victoria (contractions, number reading, breath).
- [x] Progress stages accordingly.

### Task 10: Duration check + UI + job longevity

**Files:** `script_pipeline.py`, frontend page, worker progress

- [ ] Final report: word_count, estimated_runtime, target, difference, flags (`UNDER_TARGET`, `SHORTER_RUNTIME_JUSTIFIED`, etc.).
- [ ] UI: show report on Script tab; Approve still human-gated.
- [ ] Worker progress mirrors assemble pattern: commit `job.progress` each stage (`architect|beats|chapters|...|done|failed`).
- [ ] Expect multi-minute job runtime; do not add premature stale-reclaim for `generate_script` without raising the threshold.
- [ ] Document expected LLM cost/time for 18–24 min scripts (many OpenAI calls + optional Claude).

### Task 11: Regression — credit-card project

- [ ] Project id: `419d3f26-6a28-4160-b6f4-776766652c96`.
- [ ] Supersede old approved script rev; run new pipeline from existing 8A (do not wipe claims/research).
- [ ] Acceptance: estimated ~18–24 min **or** explicit `SHORTER_RUNTIME_JUSTIFIED` with rationale; depth vs baseline 710-word / 28-beat / 480s — mechanism, human stories, reveals — not mere length.
- [ ] Manual A/B: if ~800 words can be deleted without loss → FAIL quality bar even if word count hits.

### Task 12: Tests + stop

- [ ] Unit: duration, claim filter, beat budget sum.
- [ ] Integration smoke: mock LLM returns for 2-chapter mini pipeline.
- [ ] STOP: no new text providers beyond OpenAI writer + Claude critic.

---

## Acceptance (credit-card)

Must demonstrate:

Opportunity → existing 8A → Story Architecture (script-pass) → Beat Sheet → Chapters → Assembly → Story Edit → Retention Edit → Claude Critic → Revision → Claim validation → Originality → Voice/rhythm → Duration → approve-ready script.

Report: target/recommended/final words, estimated Victoria runtime, chapter/beat counts, claim breakdown, edit issues fixed, originality result (may be soft-pass).

---

## Out of scope

- Visual/character systems (Recraft/Hailuo)
- Changing ElevenLabs voice
- Measuring Victoria WPM automatically from all historical MP3s (manual config OK first; optional follow-up job)
- Building a real Channel Bible product
- Full competitor-transcript originality engine (v2)

## Known risks (accepted)

| Risk | Mitigation |
|------|------------|
| Multi-pass LLM cost/time | Progress commits; soft-skip critic if no key; chapter-chunk critic |
| More beats → higher 8C/8D cost | Human approve before voice/assemble; no auto-chain |
| Padding disguised as depth | Duration flags + A/B quality bar on credit-card |
| Naming collision with 8A | Single `script_pipeline_json` only |
| Slice A dual path | Delete when Slice B merges |
