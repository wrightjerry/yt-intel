# Phase 4B Structure Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Spec: `docs/superpowers/specs/2026-09-05-phase4b-structure-extraction-design.md`

**Goal:** Upgrade `analyze_content` to run one Anthropic structure extract per video (tight taxonomies), persist summaries/sections, and unlock Frameworks → Structure (Hybrid 3-pane).

**Architecture:** Re-use Analyze enqueue. Bump `prompt_version` to `framework_extractor_v1`. Worker reuses 4A chunks when transcript digest matches, skips when a structure summary already exists for hash+prompt+model, else one LLM call → validate closed menus → upsert `content_structure_summaries` + `content_structure_sections`. UI maps `chunks_ready` vs `structured`; Structure tab reads new GET endpoints.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Anthropic Messages API (existing `ClaudeClient`), Next.js, Postgres

## Global Constraints

- Never overwrite `videos` / `transcripts` fact columns — derived tables only
- Closed menus only: section roles, hook devices, archetypes from spec (no free-form keys persisted)
- `analysis_version=content_v1`; structure `prompt_version=framework_extractor_v1`
- One Anthropic call per video (all chunks in one prompt) — not per chunk
- Job type remains `analyze_content`; provider `anthropic` when extracting
- Enqueue cap 30; Clear settled = completed/failed analyze jobs only
- Out of scope: research density, audience chips, Cohorts/Titles, opportunity copy
- Coverage lock: `analyzed` = structured count; separate `chunks_ready`
- Commits only when the user asks (do not auto-commit mid-plan unless requested)

## File map

| File | Responsibility |
|---|---|
| `backend/app/content/structure.py` | Taxonomies, prompt text, JSON parse/validate, timing derivation |
| `backend/app/content/analysis.py` | Keep spine helpers; export `STRUCTURE_PROMPT_VERSION`; adjust `source_hash` callers for extract |
| `backend/app/content/pipeline.py` | Enqueue skip for structured; `analyze_one` LLM path |
| `backend/app/models/content.py` | `ContentStructureSummary`, `ContentStructureSection` |
| `backend/alembic/versions/008_content_structure.py` | Migration |
| `backend/app/config.py` | `anthropic_framework_model`, `content_structure_prompt_version` |
| `backend/app/api/routes/frameworks.py` | Coverage/videos status; structure list + detail |
| `backend/app/schemas/__init__.py` | Response models |
| `backend/app/jobs/worker.py` | Pass Claude client into `analyze_one` if signature changes |
| `frontend/src/lib/api.ts` | Types + structure endpoints |
| `frontend/src/app/frameworks/page.tsx` | Analyze status/cost; Structure hybrid pane |
| `backend/tests/unit/test_content_structure.py` | Validate/parse |
| `backend/tests/integration/test_content_structure_pipeline.py` | Extract + skip with mock Claude |

---

### Task 1: Unit — taxonomy validate + parse

**Files:**
- Create: `backend/app/content/structure.py`
- Create: `backend/tests/unit/test_content_structure.py`

**Interfaces:**
- Produces: `SECTION_ROLES`, `HOOK_DEVICES`, `ARCHETYPES`, `STRUCTURE_PROMPT_VERSION`, `build_extract_prompt(chunks, *, duration_seconds)`, `parse_structure_response(text) -> dict`, `normalize_structure(raw, *, duration_seconds) -> dict` with keys `archetype`, `archetype_rationale`, `sections[]` (each: role, start_seconds, end_seconds, function_text, devices, evidence_quote, evidence_start, evidence_end), `derive_timing(sections) -> dict`

- [ ] **Step 1: Write failing unit tests**

```python
# backend/tests/unit/test_content_structure.py
from app.content.structure import normalize_structure, parse_structure_response, SECTION_ROLES

def test_normalize_maps_bad_role_to_other():
    raw = {
        "archetype": "ladder",
        "archetype_rationale": "levels of wealth",
        "sections": [
            {
                "role": "prologue",
                "start_seconds": 0,
                "end_seconds": 20,
                "function_text": "open",
                "devices": ["contradiction", "nope"],
                "evidence_quote": "so here's the thing",
                "evidence_start": 0,
                "evidence_end": 5,
            }
        ],
    }
    out = normalize_structure(raw, duration_seconds=100)
    assert out["sections"][0]["role"] == "other"
    assert out["sections"][0]["devices"] == ["contradiction"]
    assert out["archetype"] == "ladder"

def test_normalize_remaps_bad_archetype_to_playbook():
    raw = {"archetype": "epic_saga", "archetype_rationale": "x", "sections": []}
    out = normalize_structure(raw, duration_seconds=60)
    assert out["archetype"] == "playbook"
    assert "remapped" in out["archetype_rationale"].lower()

def test_parse_extracts_json_fence():
    text = 'Here:\n```json\n{"archetype":"ladder","archetype_rationale":"r","sections":[]}\n```'
    assert parse_structure_response(text)["archetype"] == "ladder"

def test_section_roles_locked():
    assert "setup" not in SECTION_ROLES
    assert "hook" in SECTION_ROLES
```

- [ ] **Step 2: Run tests — expect FAIL**

Run: `cd backend && source .venv/bin/activate && pytest tests/unit/test_content_structure.py -v`  
Expected: import / not found errors

- [ ] **Step 3: Implement `structure.py`**

```python
# backend/app/content/structure.py (core constants + normalize — full file in implementation)
STRUCTURE_PROMPT_VERSION = "framework_extractor_v1"
SECTION_ROLES = frozenset({"hook", "context", "body", "conflict", "reveal", "close", "other"})
HOOK_DEVICES = frozenset({
    "contradiction", "question", "pattern_interrupt", "financial_stakes",
    "personal_story", "countdown", "bold_claim", "pov_scenario",
})
ARCHETYPES = frozenset({
    "ladder", "hidden_mechanics", "myth_bust", "pov_regret",
    "case_breakdown", "playbook", "warning", "origin_story",
})
FALLBACK_ARCHETYPE = "playbook"
```

Rules for `normalize_structure`:
- Sort sections by `start_seconds`
- Clamp end >= start; drop empty evidence only if truly empty string → keep placeholder `"(no quote)"` for non-hook; for hook require quote or use first 120 chars of function
- Unknown role → `other`; unknown devices dropped; unknown archetype → `playbook` + rationale prefix `[remapped from X] `
- Compute `pct_duration` = (end-start)/duration * 100 when duration > 0
- `derive_timing`: first section with role `hook` → first_stake_*; first `conflict` → conflict_peak_*; first `reveal` → reveal_*

`build_extract_prompt`: include closed menus verbatim, instruct JSON-only schema matching normalize input, pass chunks as `[{index, start_seconds, end_seconds, text}]`.

- [ ] **Step 4: Run tests — expect PASS**

Run: `pytest tests/unit/test_content_structure.py -v`  
Expected: all PASS

---

### Task 2: Models + Alembic 008

**Files:**
- Modify: `backend/app/models/content.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/alembic/versions/008_content_structure.py`
- Modify: `backend/app/config.py` (add settings)

**Interfaces:**
- Produces: ORM `ContentStructureSummary`, `ContentStructureSection`
- Settings: `content_structure_prompt_version: str = "framework_extractor_v1"`, `anthropic_framework_model: str = ""` (empty → fall back to `anthropic_model`)

- [ ] **Step 1: Add models**

```python
class ContentStructureSummary(Base, TimestampMixin):
    __tablename__ = "content_structure_summaries"
    __table_args__ = (UniqueConstraint("run_id", name="uq_content_structure_summaries_run"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("content_analysis_runs.id"), nullable=False)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    archetype: Mapped[str] = mapped_column(String(64), nullable=False)
    archetype_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    first_stake_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    first_stake_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    conflict_peak_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    conflict_peak_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    reveal_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    reveal_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)

class ContentStructureSection(Base):
    __tablename__ = "content_structure_sections"
    __table_args__ = (
        UniqueConstraint("run_id", "section_index", name="uq_content_structure_sections_run_index"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("content_analysis_runs.id"), nullable=False)
    section_index: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    pct_duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    function_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    devices_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON array
    evidence_quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_start: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_end: Mapped[float | None] = mapped_column(Float, nullable=True)
```

Export from `models/__init__.py`.

- [ ] **Step 2: Write migration 008** creating both tables + indexes on `channel_id` / `video_id` for summaries. `down_revision = "007_content_analysis"` (confirm revision id string in `007_content_analysis.py`).

- [ ] **Step 3: Config**

```python
content_structure_prompt_version: str = "framework_extractor_v1"
anthropic_framework_model: str = ""  # env ANTHROPIC_FRAMEWORK_MODEL
```

- [ ] **Step 4: Apply migration**

Run: `cd backend && source .venv/bin/activate && alembic upgrade head`  
Expected: `008` applied without error

---

### Task 3: Pipeline — extract path + enqueue skip

**Files:**
- Modify: `backend/app/content/analysis.py` — keep `PROMPT_VERSION = "spine_v1"` for docs; add note that extract uses `STRUCTURE_PROMPT_VERSION` from structure.py (do **not** silently break 4A hash helpers used only for spine rebuild)
- Modify: `backend/app/content/pipeline.py`
- Modify: `backend/app/jobs/worker.py` — `analyze_one(db, job, client=...)` optional
- Modify: `backend/app/comments/claude.py` only if needed for token usage return (prefer extend complete method to return usage dict)

**Interfaces:**
- Consumes: `normalize_structure`, `build_extract_prompt`, `ClaudeCompleter`
- Produces: `framework_model(settings) -> str`, `is_structured(db, run) -> bool`, updated `analyze_one`, updated `coverage_for_channel` / video row status helpers

**Critical enqueue/skip rules (spec):**

1. `source_hash(full_text, prompt_version=STRUCTURE_PROMPT_VERSION, model=framework_model)` for extract identity  
2. **Skip enqueue** (unless `force`) only if current run is completed AND summary exists for that run with same `prompt_version`+`model` AND `run.source_hash == digest`  
3. Spine-only rows (`prompt_version=spine_v1` or no summary) **must enqueue** when user clicks Analyze  
4. Provider on new jobs: `anthropic`

- [ ] **Step 1: Helper `is_structured`**

```python
def is_structured(db: Session, run: ContentAnalysisRun | None) -> bool:
    if not run or run.status != "completed":
        return False
    return (
        db.query(ContentStructureSummary)
        .filter_by(run_id=run.id, prompt_version=STRUCTURE_PROMPT_VERSION)
        .first()
        is not None
    )
```

(Also require `summary.model == framework_model(settings)` for skip.)

- [ ] **Step 2: Update `enqueue_analyze_job`** to use extract digest + `is_structured` skip; set `provider="anthropic"`, progress `prompt_version=STRUCTURE_PROMPT_VERSION`.

- [ ] **Step 3: Rewrite `analyze_one` stages**

1. Load video/transcript (fail if missing)  
2. Build extract digest with STRUCTURE prompt + model  
3. If not force and structured with matching hash → job completed, `skipped_count=1`  
4. Ensure chunks: if run has chunks and transcript body hash portion matches… simplest path: always rebuild chunks from segments when not skipping (same as 4A upsert), then LLM  
5. Call Claude with `build_extract_prompt`; record raw in `record_raw` like classify  
6. `normalize_structure` → replace summary/sections for run; set run `prompt_version`, `model`, tokens, `cost_usd` (use same cost heuristic as classify if present, else tokens only)  
7. Job completed; on Claude/parse error → run failed + job failed  

Signature:

```python
def analyze_one(db: Session, job: IngestionJob, client: ClaudeCompleter | None = None) -> None:
```

Worker:

```python
elif job.job_type == "analyze_content":
    from app.comments.claude import ClaudeClient
    analyze_content(db, job, client=ClaudeClient())
```

- [ ] **Step 4: Update `coverage_for_channel`**

Return:

```python
{
  "eligible": ...,
  "analyzed": structured_count,      # LOCK: structured only
  "chunks_ready": chunks_ready_count, # completed run, no current structured summary
  "missing": eligible - (structured + chunks_ready),  # no completed run
  "pending": ...,
  "failed": ...,
  "analysis_version": ANALYSIS_VERSION,
  "prompt_version": STRUCTURE_PROMPT_VERSION,
}
```

Define video UI status helper used by list endpoints: `missing | chunks_ready | structured | pending | running | failed` (pending/running from open jobs win over static).

---

### Task 4: API + schemas

**Files:**
- Modify: `backend/app/api/routes/frameworks.py`
- Modify: `backend/app/schemas/__init__.py`

**Interfaces:**
- `GET /api/channels/{id}/frameworks/coverage` — new fields  
- `GET /api/channels/{id}/frameworks/videos` — `analysis_status`, `archetype`, `cost_usd`  
- `GET /api/channels/{id}/frameworks/structure/videos` — left pane list  
- `GET /api/channels/{id}/frameworks/structure?video_id=` — detail payload  
- `POST .../analyze` — require `anthropic_api_key` like classify (400 if missing)

Detail response shape:

```json
{
  "video": {"id", "title", "published_at", "duration_seconds", "view_count", "relative_performance", "performance_bucket"},
  "status": "structured|chunks_ready|missing|...",
  "summary": {"archetype", "archetype_rationale", "model", "prompt_version", "cost_usd", "timing": {...}} | null,
  "sections": [{"section_index", "role", "start_seconds", "end_seconds", "pct_duration", "function_text", "devices", "evidence_quote", "evidence_start", "evidence_end"}]
}
```

- [ ] **Step 1: Add schemas** `FrameworkStructureVideoRow`, `FrameworkStructureDetail`, extend `FrameworkCoverage`  
- [ ] **Step 2: Implement routes**; 404 channel; 400 if `video_id` missing on detail  
- [ ] **Step 3: Analyze POST** — if no API key, HTTP 400 `"ANTHROPIC_API_KEY is not set"`

---

### Task 5: Frontend — Analyze updates + Structure hybrid

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/app/frameworks/page.tsx`

**Interfaces:**
- Consumes: coverage `chunks_ready`/`analyzed`, structure list/detail endpoints  
- Match existing dark theme tokens (`bg-ink`, `text-amber`, `border-line`, `text-mute`)

- [ ] **Step 1: API client types + methods**

```typescript
frameworksStructureVideos: (id: string) => request<...>(`/api/channels/${id}/frameworks/structure/videos`),
frameworksStructure: (id: string, videoId: string) =>
  request<...>(`/api/channels/${id}/frameworks/structure?video_id=${encodeURIComponent(videoId)}`),
```

- [ ] **Step 2: Analyze tab** — coverage strip includes `chunks_ready`; status column shows `chunks_ready`/`structured`; show `cost_usd` when present; keep Clear on job queue.

- [ ] **Step 3: Structure tab** — replace “unlocks in 4B” with Hybrid:

  - Left: cohort chips (breakout/strong/major_outlier | normal | underperformer/severe); list; selected border amber; dim non-structured  
  - Center: fingerprint flex bar from `pct_duration`; click sets `activeSection`; show function, devices, evidence  
  - Right: archetype, rationale, timing  
  - Empty states per spec  

- [ ] **Step 4: Manual smoke** — load `/frameworks`, switch tabs, no console errors with Willie (even before extract).

---

### Task 6: Integration test + verify

**Files:**
- Create: `backend/tests/integration/test_content_structure_pipeline.py`
- Update cleanup in fixture to delete structure tables before runs/chunks

**Interfaces:**
- Mock Claude returning fixed JSON with hook+body+close and archetype `ladder`

- [ ] **Step 1: Write integration test**

```python
class FakeClaude:
    def complete(self, *, system, messages, model, max_tokens=..., temperature=...):
        return json.dumps({
            "archetype": "ladder",
            "archetype_rationale": "levels",
            "sections": [{
                "role": "hook", "start_seconds": 0, "end_seconds": 10,
                "function_text": "grab", "devices": ["contradiction"],
                "evidence_quote": "hello world", "evidence_start": 0, "evidence_end": 3,
            }]
        }), {"input_tokens": 100, "output_tokens": 50}

def test_extract_then_skip(db):
    # setup eligible video like 4A fixture
    jobs = enqueue_for_videos(db, channel.id, [video.id], force=True)
    assert len(jobs) == 1
    analyze_one(db, jobs[0], client=FakeClaude())
    assert db.query(ContentStructureSummary).filter_by(video_id=video.id).count() == 1
    assert db.query(ContentStructureSection).count() >= 1
    again = enqueue_for_videos(db, channel.id, [video.id], force=False)
    assert again == []  # skipped — already structured
```

Adjust `FakeClaude` / `ClaudeCompleter` to whatever `complete` returns today (if it returns only text, keep that and stub tokens on job as None or zeros).

- [ ] **Step 2: Run unit + integration**

Run: `pytest tests/unit/test_content_structure.py tests/unit/test_content_analysis.py tests/integration/test_content_structure_pipeline.py tests/integration/test_content_analysis_pipeline.py -q`  
Expected: all PASS (update 4A integration if coverage field semantics break assertions — fix tests to expect `analyzed=0` until structured)

- [ ] **Step 3: Manual Willie** — Analyze 15 cohort on Willie → Structure tab shows fingerprint; second Analyze skips; Clear settled works

---

## Spec coverage checklist

| Spec item | Task |
|---|---|
| Tight taxonomies + normalize | 1 |
| Summaries/sections tables | 2 |
| Re-use Analyze + anthropic extract + skip | 3 |
| Coverage `analyzed`=structured, `chunks_ready` | 3–4 |
| Structure API | 4 |
| Hybrid Structure UI + Analyze status/cost | 5 |
| Tests + Willie manual | 6 |
| No research/audience | 5 (omit) |
| One call/video | 3 |

## Plan self-review

- No TBD steps; enqueue skip vs spine clearly specified (spine must re-enqueue).  
- `devices_json` column name chosen to avoid SQLAlchemy `devices` reserved confusion — map to API field `devices`.  
- Claude `complete` return shape must match existing `ClaudeClient` — implementer checks `comments/claude.py` and adapts FakeClaude.  
- 4A integration tests that assert `analyzed == 1` for spine-only must be updated in Task 6.

---

**Plan complete and saved to `docs/superpowers/plans/2026-09-05-phase4b-structure-extraction.md`.**

Two execution options:

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks  
2. **Inline Execution** — this session, executing-plans with checkpoints  

Which approach?
