# Phase 4C Cohorts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Spec: `docs/superpowers/specs/2026-09-05-phase4c-cohorts-design.md`

**Goal:** Ship Frameworks → Cohorts with a deterministic Breakout/Normal/Under board (+ evidence table) and a two-video Compare mode, using existing 4B structure data only.

**Architecture:** Add `app/content/cohorts.py` to bucket structured videos and compute medians/modes. Expose `GET /api/channels/{id}/frameworks/cohorts`. Frontend Cohorts tab: Board | Compare; Board consumes cohorts payload; Compare reuses structure detail × 2. No migrations, no LLM.

**Tech Stack:** FastAPI, SQLAlchemy, Next.js, existing `video_performance_metrics` + `content_structure_*`

## Global Constraints

- No new DB tables / Alembic migrations
- No Anthropic calls in 4C
- Cohort bucket sets must match `OUTLIER_BUCKETS` / `NORMAL_BUCKETS` / `UNDER_BUCKETS` in `backend/app/content/analysis.py` (and Structure UI filters)
- Population = eligible + structured only
- Out of scope: research density, audience chips, Titles, opportunity copy, cross-channel board
- Commits only when the user asks (do not auto-commit unless requested)
- Preserve overflow hardening (`min-w-0`, `break-words`) on new UI

## File map

| File | Responsibility |
|---|---|
| `backend/app/content/cohorts.py` | Bucket helpers, median/mode, `build_cohorts_board(db, channel_id)` |
| `backend/app/schemas/__init__.py` | `FrameworkCohortsOut`, cohort column + video row models |
| `backend/app/api/routes/frameworks.py` | `GET .../frameworks/cohorts` |
| `backend/tests/unit/test_content_cohorts.py` | Pure aggregate + bucket tests |
| `backend/tests/integration/test_frameworks_cohorts.py` | Endpoint with seeded videos |
| `frontend/src/lib/api.ts` | Types + `frameworksCohorts` |
| `frontend/src/app/frameworks/page.tsx` | Enable Cohorts tab; `CohortsPanel` Board + Compare |

---

### Task 1: Unit — cohort aggregates

**Files:**
- Create: `backend/app/content/cohorts.py`
- Create: `backend/tests/unit/test_content_cohorts.py`

**Interfaces:**
- Consumes: `OUTLIER_BUCKETS`, `NORMAL_BUCKETS`, `UNDER_BUCKETS` from `app.content.analysis`
- Produces:
  - `cohort_key_for_bucket(bucket: str | None) -> Literal["breakout","normal","under"] | None`
  - `median(values: list[float]) -> float | None`
  - `mode_with_share(values: list[str]) -> tuple[str | None, float | None]`  # share in `[0,1]`
  - `summarize_cohort(rows: list[dict]) -> dict` with keys `n`, `median_hook_seconds`, `top_archetype`, `top_archetype_share`, `top_hook_device`, `top_hook_device_share`, `median_first_stake_start`, `videos`

Each input row for `summarize_cohort`:

```python
{
  "id": str,
  "title": str,
  "relative_performance": float | None,
  "performance_bucket": str | None,
  "hook_seconds": float | None,
  "archetype": str,
  "hook_devices": list[str],
  "first_stake_start": float | None,
}
```

- [ ] **Step 1: Write failing unit tests**

```python
# backend/tests/unit/test_content_cohorts.py
from app.content.cohorts import cohort_key_for_bucket, median, mode_with_share, summarize_cohort

def test_cohort_key_maps_structure_filters():
    assert cohort_key_for_bucket("breakout") == "breakout"
    assert cohort_key_for_bucket("strong") == "breakout"
    assert cohort_key_for_bucket("major_outlier") == "breakout"
    assert cohort_key_for_bucket("normal") == "normal"
    assert cohort_key_for_bucket("underperformer") == "under"
    assert cohort_key_for_bucket("severe_underperformer") == "under"
    assert cohort_key_for_bucket(None) is None
    assert cohort_key_for_bucket("unknown") is None

def test_median_even_odd():
    assert median([1.0, 3.0, 2.0]) == 2.0
    assert median([1.0, 2.0, 3.0, 4.0]) == 2.5
    assert median([]) is None

def test_mode_with_share():
    label, share = mode_with_share(["ladder", "ladder", "playbook"])
    assert label == "ladder"
    assert share == 2 / 3

def test_summarize_empty():
    out = summarize_cohort([])
    assert out["n"] == 0
    assert out["top_archetype"] is None
    assert out["videos"] == []

def test_summarize_hook_and_archetype():
    rows = [
        {
            "id": "a",
            "title": "A",
            "relative_performance": 3.0,
            "performance_bucket": "breakout",
            "hook_seconds": 10.0,
            "archetype": "ladder",
            "hook_devices": ["pov_scenario", "contradiction"],
            "first_stake_start": 5.0,
        },
        {
            "id": "b",
            "title": "B",
            "relative_performance": 2.0,
            "performance_bucket": "strong",
            "hook_seconds": 30.0,
            "archetype": "ladder",
            "hook_devices": ["pov_scenario"],
            "first_stake_start": 15.0,
        },
        {
            "id": "c",
            "title": "C",
            "relative_performance": 1.0,
            "performance_bucket": "breakout",
            "hook_seconds": 20.0,
            "archetype": "playbook",
            "hook_devices": [],
            "first_stake_start": None,
        },
    ]
    out = summarize_cohort(rows)
    assert out["n"] == 3
    assert out["median_hook_seconds"] == 20.0
    assert out["top_archetype"] == "ladder"
    assert abs(out["top_archetype_share"] - 2 / 3) < 1e-9
    assert out["top_hook_device"] == "pov_scenario"
    assert out["median_first_stake_start"] == 10.0
```

- [ ] **Step 2: Run tests — expect FAIL (module missing)**

Run: `cd backend && source .venv/bin/activate && pytest tests/unit/test_content_cohorts.py -v`  
Expected: import error or collection failure

- [ ] **Step 3: Implement `cohorts.py`**

```python
# backend/app/content/cohorts.py
from __future__ import annotations

from collections import Counter
from typing import Any, Literal

from app.content.analysis import NORMAL_BUCKETS, OUTLIER_BUCKETS, UNDER_BUCKETS

CohortKey = Literal["breakout", "normal", "under"]

def cohort_key_for_bucket(bucket: str | None) -> CohortKey | None:
    if not bucket:
        return None
    if bucket in OUTLIER_BUCKETS:
        return "breakout"
    if bucket in NORMAL_BUCKETS:
        return "normal"
    if bucket in UNDER_BUCKETS:
        return "under"
    return None

def median(values: list[float]) -> float | None:
    if not values:
        return None
    xs = sorted(values)
    n = len(xs)
    mid = n // 2
    if n % 2:
        return float(xs[mid])
    return float(xs[mid - 1] + xs[mid]) / 2.0

def mode_with_share(values: list[str]) -> tuple[str | None, float | None]:
    if not values:
        return None, None
    counts = Counter(values)
    label, n = counts.most_common(1)[0]
    return label, n / len(values)

def summarize_cohort(rows: list[dict[str, Any]]) -> dict[str, Any]:
    hooks = [float(r["hook_seconds"]) for r in rows if r.get("hook_seconds") is not None]
    stakes = [float(r["first_stake_start"]) for r in rows if r.get("first_stake_start") is not None]
    archetypes = [str(r["archetype"]) for r in rows if r.get("archetype")]
    devices: list[str] = []
    for r in rows:
        for d in r.get("hook_devices") or []:
            devices.append(str(d))
    top_a, share_a = mode_with_share(archetypes)
    top_d, share_d = mode_with_share(devices)
    # device share: among videos with ≥1 device (spec); recompute if needed
    videos_with_dev = [r for r in rows if r.get("hook_devices")]
    if videos_with_dev and top_d:
        hit = sum(1 for r in videos_with_dev if top_d in (r.get("hook_devices") or []))
        share_d = hit / len(videos_with_dev)
    return {
        "n": len(rows),
        "median_hook_seconds": median(hooks),
        "top_archetype": top_a,
        "top_archetype_share": share_a,
        "top_hook_device": top_d,
        "top_hook_device_share": share_d,
        "median_first_stake_start": median(stakes),
        "videos": list(rows),
    }
```

Adjust device-share logic so unit test for `pov_scenario` passes (2 of 2 videos with devices, or 2/3 if counting empty — prefer videos-with-devices: 2/2 = 1.0). Update test expectation to `== 1.0` if using that definition.

- [ ] **Step 4: Run tests — expect PASS**

Run: `pytest tests/unit/test_content_cohorts.py -v`  
Expected: all PASS

---

### Task 2: Board builder + schemas + API

**Files:**
- Modify: `backend/app/content/cohorts.py` — add `build_cohorts_board(db, channel_id) -> dict`
- Modify: `backend/app/schemas/__init__.py` — response models
- Modify: `backend/app/api/routes/frameworks.py` — route
- Create: `backend/tests/integration/test_frameworks_cohorts.py`

**Interfaces:**
- Consumes: `list_eligible_videos`, `is_structured`, structure summaries/sections, `VideoPerformanceMetric`
- Produces: `build_cohorts_board` returning `{ channel_id, prompt_version, cohorts: { breakout, normal, under } }`
- Route: `GET /channels/{channel_id}/frameworks/cohorts` → `FrameworkCohortsOut`

- [ ] **Step 1: Write failing integration test**

Seed 3 eligible structured videos (or reuse fixtures from `test_content_structure_pipeline.py` patterns) with buckets breakout/normal/under; assert:

```python
def test_frameworks_cohorts_endpoint(client, db, channel_with_structured_videos):
    r = client.get(f"/api/channels/{channel_id}/frameworks/cohorts")
    assert r.status_code == 200
    body = r.json()
    assert body["cohorts"]["breakout"]["n"] >= 1
    assert "median_hook_seconds" in body["cohorts"]["breakout"]
    assert isinstance(body["cohorts"]["breakout"]["videos"], list)
```

Use the project’s existing TestClient / DB fixture style from other frameworks integration tests. If seeding is heavy, test `build_cohorts_board` at integration level with SQLAlchemy session + minimal inserts.

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement `build_cohorts_board`**

Pseudo-logic:

1. `eligible = list_eligible_videos(db, channel_id)`
2. For each video: load latest structure summary for channel; skip if not `is_structured`
3. Load hook section (`role==hook`) → `hook_seconds = end - start`
4. Parse `devices_json` for hook
5. Load performance metric → bucket + relative_performance
6. `cohort_key_for_bucket` → append to breakout/normal/under lists
7. `summarize_cohort` each list
8. Return payload with `STRUCTURE_PROMPT_VERSION`

- [ ] **Step 4: Add Pydantic models + route**

```python
# schemas (sketch)
class FrameworkCohortVideoRow(BaseModel):
    id: str
    title: str
    relative_performance: float | None
    performance_bucket: str | None
    hook_seconds: float | None
    archetype: str
    hook_devices: list[str]
    first_stake_start: float | None

class FrameworkCohortColumn(BaseModel):
    n: int
    median_hook_seconds: float | None
    top_archetype: str | None
    top_archetype_share: float | None
    top_hook_device: str | None
    top_hook_device_share: float | None
    median_first_stake_start: float | None
    videos: list[FrameworkCohortVideoRow]

class FrameworkCohortsOut(BaseModel):
    channel_id: str
    prompt_version: str
    cohorts: dict[str, FrameworkCohortColumn]  # breakout, normal, under
```

Wire GET in `frameworks.py` next to structure routes.

- [ ] **Step 5: Run integration + unit — expect PASS**

Run: `pytest tests/unit/test_content_cohorts.py tests/integration/test_frameworks_cohorts.py -v`

---

### Task 3: Frontend API + enable Cohorts tab shell

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/app/frameworks/page.tsx` — enable cohorts tab; remove soon placeholder; mount `CohortsPanel`

**Interfaces:**
- Produces: `api.frameworksCohorts(channelId)` → typed board
- UI: `tab=cohorts` works; Titles remains soon

- [ ] **Step 1: Add types + client method** matching `FrameworkCohortsOut`

- [ ] **Step 2: Change tab config** from `["cohorts", "Cohorts", true]` to `false` (enabled)

- [ ] **Step 3: Render `<CohortsPanel channelId={channelId} />` when `tab === "cohorts"`** (stub Board text OK if Task 4 fills UI same PR/session)

- [ ] **Step 4: Manual** — open `/frameworks?tab=cohorts` — no “soon”; network call returns JSON for Willie/Sketchinance

---

### Task 4: Board UI + evidence table

**Files:**
- Modify: `frontend/src/app/frameworks/page.tsx` — `CohortsPanel` Board mode

**Interfaces:**
- Consumes: `api.frameworksCohorts`
- UI state: `mode: "board" | "compare"`, `focus: { cohort, kind: "archetype" | "device" } | null`

- [ ] **Step 1: Board layout** — three columns; show n + metrics; empty cohort muted

- [ ] **Step 2: Click top archetype (or device)** — set focus; filter `cohorts[key].videos` where archetype matches (or device in hook_devices)

- [ ] **Step 3: Evidence table** under board — columns per spec; sort Breakout/Normal by rel perf desc, Under asc; show “Showing k of n”

- [ ] **Step 4: Overflow** — `min-w-0`, scroll wrapper, `break-words` on titles

- [ ] **Step 5: Manual** — Sketchinance Breakout vs Under top archetypes differ; evidence rows match

---

### Task 5: Compare mode

**Files:**
- Modify: `frontend/src/app/frameworks/page.tsx` — Compare submode
- Reuse: `api.frameworksStructureDetail` / structure list endpoints already used by StructurePanel

**Interfaces:**
- Select A/B from structured videos (`structure_status === "structured"`)
- Load detail for each; render dual fingerprint + archetype + hook devices + timing + cost
- Optional URL: `mode=compare&a=&b=` via existing `setParams`

- [ ] **Step 1: Mode toggle Board | Compare**

- [ ] **Step 2: Two `<select>` or combobox lists** of structured titles

- [ ] **Step 3: Side-by-side panes** reusing `FINGERPRINT_COLORS` / section strip from StructurePanel (extract shared helper in same file if needed to avoid drift)

- [ ] **Step 4: Manual** — Willie: compare a `ladder` Every Level vs a `pov_regret` POV title

---

### Task 6: Verification + progress

**Files:**
- Modify: `.superpowers/sdd/progress.md` — Phase 4C tasks + sign-off notes
- Optionally touch: `docs/architecture.md` Phase 4C line → built

- [ ] **Step 1: Run full relevant tests**

```bash
cd backend && source .venv/bin/activate
pytest tests/unit/test_content_cohorts.py tests/integration/test_frameworks_cohorts.py tests/ -k "structure or cohort or framework" -q
```

Expected: all selected PASS

- [ ] **Step 2: Live API check**

```bash
# Willie + Sketchinance coverage-style spot check
curl -s "http://localhost:8000/api/channels/<willie_id>/frameworks/cohorts" | python -m json.tool | head -60
```

Expected: three cohort keys; `n` sums ≤ structured count; Willie breakout top_archetype often ladder-ish

- [ ] **Step 3: Update progress.md** with Task 1–5 complete + manual notes

- [ ] **Step 4: Do not start 4D/Phase 5 unless asked**

---

## Spec coverage checklist

| Spec item | Task |
|---|---|
| Board 3 columns + metrics | 1–2, 4 |
| Bucket membership = Structure filters | 1 |
| Evidence drill-down | 4 |
| Compare A/B | 5 |
| Enable Cohorts tab | 3 |
| No LLM / no migrations | Global + all tasks |
| Overflow hardening | 4–5 |
| Tests | 1, 2, 6 |

## Self-review notes

- Device share: prefer share among videos with ≥1 hook device (documented in Task 1); keep unit test aligned
- Do not add research density fields even if mockup shows them
- `frameworks/page.tsx` is large — keep `CohortsPanel` as a function component in the same file unless it exceeds ~250 lines, then split to `frontend/src/app/frameworks/CohortsPanel.tsx`
