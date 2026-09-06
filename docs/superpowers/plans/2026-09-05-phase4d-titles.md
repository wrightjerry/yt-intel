# Phase 4D Titles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Spec: `docs/superpowers/specs/2026-09-05-phase4d-titles-design.md`

**Goal:** Ship Frameworks → Titles with a deterministic Breakout/Normal/Under formula board (+ evidence) and thin formula↔archetype alignment, using structured videos only.

**Architecture:** Add `app/content/title_formulas.py` (classifier + alignment map) and `app/content/titles_board.py` (reuse `cohort_key_for_bucket` / `median` / `mode_with_share` from `cohorts.py`). Expose `GET /api/channels/{id}/frameworks/titles`. Frontend `TitlesPanel` mirrors Cohorts board+evidence without Compare. No migrations, no LLM.

**Tech Stack:** FastAPI, SQLAlchemy, Next.js, existing structure + performance metrics + Phase 1 `analyze_title`

## Global Constraints

- No new DB tables / Alembic migrations
- No Anthropic calls in 4D
- Cohort bucket sets must match `OUTLIER_BUCKETS` / `NORMAL_BUCKETS` / `UNDER_BUCKETS` via `cohort_key_for_bucket` from `backend/app/content/cohorts.py`
- Population = eligible + structured only
- `formula_version` = `title_formula_v1`
- Match order normative: every_level → pov_i → how_to → number_list → exposed_warning → vs_contrast → currency_stakes → question → other
- Out of scope: title rewrite, LLM labels, Compare mode, thumbnails, opportunity copy, cross-channel
- Commits only when the user asks (do not auto-commit unless requested)
- Preserve overflow hardening (`min-w-0`, `break-words`) on new UI

## File map

| File | Responsibility |
|---|---|
| `backend/app/content/title_formulas.py` | `FORMULA_VERSION`, `classify_title`, `alignment_for`, word count helpers |
| `backend/app/content/titles_board.py` | `summarize_titles_cohort`, `build_titles_board` |
| `backend/app/schemas/__init__.py` | `FrameworkTitlesVideoRow`, `FrameworkTitlesColumn`, `FrameworkTitlesOut` |
| `backend/app/api/routes/frameworks.py` | `GET .../frameworks/titles` |
| `backend/tests/unit/test_title_formulas.py` | Classifier + alignment unit tests |
| `backend/tests/unit/test_titles_board.py` | Aggregate unit tests |
| `backend/tests/integration/test_frameworks_titles.py` | Endpoint with seeded structured videos |
| `frontend/src/lib/api.ts` | Types + `frameworksTitles` |
| `frontend/src/app/frameworks/TitlesPanel.tsx` | Board + evidence UI |
| `frontend/src/app/frameworks/page.tsx` | Enable Titles tab; mount `TitlesPanel` |

---

### Task 1: Title formula classifier + alignment

**Files:**
- Create: `backend/app/content/title_formulas.py`
- Create: `backend/tests/unit/test_title_formulas.py`

**Interfaces:**
- Consumes: optionally `analyze_title` from `app.metrics.titles` for currency/question helpers
- Produces:
  - `FORMULA_VERSION: str` = `"title_formula_v1"`
  - `FORMULAS: frozenset[str]` including `other`
  - `classify_title(title: str | None) -> str`
  - `alignment_for(formula: str, archetype: str | None) -> Literal["aligned","mismatch","unknown"]`
  - `ALIGNED_ARCHETYPES: dict[str, frozenset[str]]` per spec map

- [ ] **Step 1: Write failing unit tests**

```python
# backend/tests/unit/test_title_formulas.py
from app.content.title_formulas import alignment_for, classify_title

def test_every_level():
    assert classify_title("Every Level of Wealth Explained") == "every_level"
    assert classify_title("every level of banking") == "every_level"

def test_how_to_beats_question():
    assert classify_title("How to Build Passive Income") == "how_to"
    assert classify_title("Why Did This Bank Fail?") == "question"

def test_pov_i():
    assert classify_title("I Regret Buying This Stock") == "pov_i"
    assert classify_title("My $10k Mistake") == "pov_i"

def test_number_list():
    assert classify_title("7 Ways Banks Steal From You") == "number_list"

def test_exposed_warning():
    assert classify_title("The Dark Side of Credit Cards Exposed") == "exposed_warning"

def test_vs_contrast():
    assert classify_title("Index Funds vs Active Trading") == "vs_contrast"

def test_currency_stakes():
    assert classify_title("This Startup Hit $2B Valuation") == "currency_stakes"

def test_other():
    assert classify_title("Banking Basics") == "other"

def test_alignment_map():
    assert alignment_for("every_level", "ladder") == "aligned"
    assert alignment_for("every_level", "pov_regret") == "mismatch"
    assert alignment_for("other", "ladder") == "unknown"
    assert alignment_for("pov_i", None) == "unknown"
    assert alignment_for("how_to", "playbook") == "aligned"
    assert alignment_for("question", "myth_bust") == "aligned"
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
cd backend && source .venv/bin/activate
pytest tests/unit/test_title_formulas.py -v
```

Expected: FAIL (module missing)

- [ ] **Step 3: Implement `title_formulas.py`**

```python
# backend/app/content/title_formulas.py
from __future__ import annotations

import re
from typing import Literal

from app.metrics.titles import analyze_title

FORMULA_VERSION = "title_formula_v1"

FORMULAS = frozenset(
    {
        "every_level",
        "pov_i",
        "how_to",
        "number_list",
        "exposed_warning",
        "vs_contrast",
        "currency_stakes",
        "question",
        "other",
    }
)

ALIGNED_ARCHETYPES: dict[str, frozenset[str]] = {
    "every_level": frozenset({"ladder"}),
    "pov_i": frozenset({"pov_regret", "origin_story"}),
    "exposed_warning": frozenset({"warning", "hidden_mechanics"}),
    "how_to": frozenset({"playbook"}),
    "number_list": frozenset({"ladder", "playbook", "case_breakdown"}),
    "currency_stakes": frozenset({"hidden_mechanics", "case_breakdown", "warning"}),
    "question": frozenset({"myth_bust", "hidden_mechanics"}),
    "vs_contrast": frozenset({"myth_bust", "case_breakdown"}),
}

_EVERY_LEVEL = re.compile(r"every\s+level(?:\s+of)?\b", re.I)
_POV_I = re.compile(r"^(?:i|i've|i'm|my)\b", re.I)
_HOW_TO = re.compile(r"\b(?:how\s+to|the\s+way\s+to|ways\s+to)\b", re.I)
_NUMBER_LIST = re.compile(
    r"^\d|\b\d+\s+(?:things|ways|levels|types|steps|reasons|secrets)\b",
    re.I,
)
_EXPOSED = re.compile(
    r"\b(?:exposed|warning|scandal|scam|fraud|truth\s+about|dark\s+side|collapse)\b",
    re.I,
)
_VS = re.compile(r"\s+vs\.?\s+|\s+versus\s+", re.I)
_LEADING_Q = re.compile(
    r"^(?:who|what|why|how|when|where|is|are|can|should|will|did|does|do)\b",
    re.I,
)

Alignment = Literal["aligned", "mismatch", "unknown"]


def classify_title(title: str | None) -> str:
    text = (title or "").strip()
    if not text:
        return "other"
    if _EVERY_LEVEL.search(text):
        return "every_level"
    if _POV_I.match(text):
        return "pov_i"
    if _HOW_TO.search(text):
        return "how_to"
    if _NUMBER_LIST.search(text):
        return "number_list"
    if _EXPOSED.search(text):
        return "exposed_warning"
    if _VS.search(text):
        return "vs_contrast"
    feats = analyze_title(text)
    if feats.title_contains_currency:
        return "currency_stakes"
    if feats.title_contains_question or _LEADING_Q.match(text):
        return "question"
    return "other"


def alignment_for(formula: str, archetype: str | None) -> Alignment:
    if formula == "other" or not archetype:
        return "unknown"
    allowed = ALIGNED_ARCHETYPES.get(formula)
    if not allowed:
        return "unknown"
    if archetype in allowed:
        return "aligned"
    return "mismatch"
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
pytest tests/unit/test_title_formulas.py -v
```

---

### Task 2: Titles board aggregates

**Files:**
- Create: `backend/app/content/titles_board.py`
- Create: `backend/tests/unit/test_titles_board.py`

**Interfaces:**
- Consumes: `cohort_key_for_bucket`, `median`, `mode_with_share`, `COHORT_KEYS` from `app.content.cohorts`; `classify_title`, `alignment_for`, `FORMULA_VERSION` from `title_formulas`; `list_eligible_videos`, `is_structured`, `framework_model` from pipeline; models as in cohorts board
- Produces:
  - `summarize_titles_cohort(rows: list[dict]) -> dict` with keys `n`, `top_formula`, `top_formula_share`, `alignment_rate`, `mismatch_n`, `median_title_words`, `question_rate`, `videos`
  - `build_titles_board(db: Session, channel_id: str) -> dict`

Each input row for `summarize_titles_cohort`:

```python
{
  "id": str,
  "title": str,
  "relative_performance": float | None,
  "performance_bucket": str | None,
  "formula": str,
  "alignment": str,
  "archetype": str,
  "title_word_count": int,
  "has_question": bool,
}
```

- [ ] **Step 1: Write failing unit tests**

```python
# backend/tests/unit/test_titles_board.py
from app.content.titles_board import summarize_titles_cohort

def test_summarize_empty():
    out = summarize_titles_cohort([])
    assert out["n"] == 0
    assert out["top_formula"] is None
    assert out["alignment_rate"] is None
    assert out["mismatch_n"] == 0
    assert out["videos"] == []

def test_summarize_formulas_and_alignment():
    rows = [
        {
            "id": "a",
            "title": "Every Level of A",
            "relative_performance": 3.0,
            "performance_bucket": "breakout",
            "formula": "every_level",
            "alignment": "aligned",
            "archetype": "ladder",
            "title_word_count": 4,
            "has_question": False,
        },
        {
            "id": "b",
            "title": "Every Level of B",
            "relative_performance": 2.0,
            "performance_bucket": "strong",
            "formula": "every_level",
            "alignment": "aligned",
            "archetype": "ladder",
            "title_word_count": 4,
            "has_question": False,
        },
        {
            "id": "c",
            "title": "Why Banks Fail?",
            "relative_performance": 1.1,
            "performance_bucket": "breakout",
            "formula": "question",
            "alignment": "mismatch",
            "archetype": "ladder",
            "title_word_count": 3,
            "has_question": True,
        },
    ]
    out = summarize_titles_cohort(rows)
    assert out["n"] == 3
    assert out["top_formula"] == "every_level"
    assert out["top_formula_share"] == 2 / 3
    assert out["alignment_rate"] == 2 / 3
    assert out["mismatch_n"] == 1
    assert out["question_rate"] == 1 / 3
    assert out["median_title_words"] == 4.0
```

- [ ] **Step 2: Run — expect FAIL**

```bash
pytest tests/unit/test_titles_board.py -v
```

- [ ] **Step 3: Implement `summarize_titles_cohort` + `build_titles_board`**

`build_titles_board` logic (mirror `build_cohorts_board`, skip hook sections):

1. `eligible = list_eligible_videos(db, channel_id)`
2. Load runs, summaries, perfs (same filters as cohorts: `all_longform` + `calculation_version`)
3. Keep only `is_structured` + summary present
4. For each: `formula = classify_title(video.title)`, `alignment = alignment_for(formula, summary.archetype)`, features via `analyze_title`
5. `cohort_key_for_bucket(perf.performance_bucket)` → append row
6. Return `{ channel_id, formula_version: FORMULA_VERSION, cohorts: {k: summarize...} }`

```python
def summarize_titles_cohort(rows: list[dict]) -> dict:
    from app.content.cohorts import median, mode_with_share

    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "top_formula": None,
            "top_formula_share": None,
            "alignment_rate": None,
            "mismatch_n": 0,
            "median_title_words": None,
            "question_rate": None,
            "videos": [],
        }
    top, share = mode_with_share([str(r["formula"]) for r in rows])
    aligned = sum(1 for r in rows if r.get("alignment") == "aligned")
    mismatch_n = sum(1 for r in rows if r.get("alignment") == "mismatch")
    words = [float(r["title_word_count"]) for r in rows if r.get("title_word_count") is not None]
    q = sum(1 for r in rows if r.get("has_question") or r.get("formula") == "question")
    return {
        "n": n,
        "top_formula": top,
        "top_formula_share": share,
        "alignment_rate": aligned / n,
        "mismatch_n": mismatch_n,
        "median_title_words": median(words),
        "question_rate": q / n,
        "videos": list(rows),
    }
```

- [ ] **Step 4: Run unit — expect PASS**

```bash
pytest tests/unit/test_title_formulas.py tests/unit/test_titles_board.py -v
```

---

### Task 3: API schemas + route + integration

**Files:**
- Modify: `backend/app/schemas/__init__.py` — add titles models after cohorts models (~line 509)
- Modify: `backend/app/api/routes/frameworks.py` — add GET next to cohorts route
- Create: `backend/tests/integration/test_frameworks_titles.py`

**Interfaces:**
- Produces: `GET /api/channels/{channel_id}/frameworks/titles` → `FrameworkTitlesOut`

```python
class FrameworkTitlesVideoRow(BaseModel):
    id: str
    title: str
    relative_performance: float | None = None
    performance_bucket: str | None = None
    formula: str
    alignment: str
    archetype: str
    title_word_count: int | None = None
    has_question: bool = False

class FrameworkTitlesColumn(BaseModel):
    n: int
    top_formula: str | None = None
    top_formula_share: float | None = None
    alignment_rate: float | None = None
    mismatch_n: int = 0
    median_title_words: float | None = None
    question_rate: float | None = None
    videos: list[FrameworkTitlesVideoRow] = Field(default_factory=list)

class FrameworkTitlesOut(BaseModel):
    channel_id: str
    formula_version: str
    cohorts: dict[str, FrameworkTitlesColumn]
```

Route sketch (mirror cohorts):

```python
@router.get("/channels/{channel_id}/frameworks/titles", response_model=FrameworkTitlesOut)
def frameworks_titles(channel_id: str, db: Session = Depends(get_db)):
    channel = require_channel(db, channel_id)
    raw = build_titles_board(db, channel.id)
    cohorts = {
        key: FrameworkTitlesColumn(
            n=col["n"],
            top_formula=col["top_formula"],
            top_formula_share=col["top_formula_share"],
            alignment_rate=col["alignment_rate"],
            mismatch_n=col["mismatch_n"],
            median_title_words=col["median_title_words"],
            question_rate=col["question_rate"],
            videos=[FrameworkTitlesVideoRow(**v) for v in col["videos"]],
        )
        for key, col in raw["cohorts"].items()
    }
    return FrameworkTitlesOut(
        channel_id=raw["channel_id"],
        formula_version=raw["formula_version"],
        cohorts=cohorts,
    )
```

- [ ] **Step 1: Add schemas + route + imports**

- [ ] **Step 2: Integration test** — seed 3 structured videos (reuse FakeClaude + analyze pattern from `test_frameworks_cohorts.py` with prefix `vidFT%`), titles:
  - breakout: `"Every Level of Wealth"` + ladder → aligned every_level
  - normal: `"Banking Basics"` → other/unknown
  - under: `"I Regret This Stock"` — if FakeClaude always returns ladder, alignment for pov_i is mismatch (acceptable); assert formulas + cohort n

Alternatively set FakeClaude archetype per call via a queue if needed for one aligned pov case.

Minimal assertions:

```python
def test_titles_board_endpoint(client, db_session):
    # after seed + extract...
    board = build_titles_board(db_session, channel.id)
    assert board["formula_version"] == "title_formula_v1"
    assert "breakout" in board["cohorts"]
    r = client.get(f"/api/channels/{channel.id}/frameworks/titles")
    assert r.status_code == 200
    body = r.json()
    assert body["formula_version"] == "title_formula_v1"
    assert sum(body["cohorts"][k]["n"] for k in ("breakout", "normal", "under")) >= 1
```

Copy wipe/seed scaffolding from `tests/integration/test_frameworks_cohorts.py`, change YT id / `vidFT` prefix / titles.

- [ ] **Step 3: Run**

```bash
pytest tests/unit/test_title_formulas.py tests/unit/test_titles_board.py tests/integration/test_frameworks_titles.py -v
```

Expected: PASS

---

### Task 4: Frontend API + TitlesPanel + enable tab

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Create: `frontend/src/app/frameworks/TitlesPanel.tsx`
- Modify: `frontend/src/app/frameworks/page.tsx`

**Interfaces:**
- Produces: `api.frameworksTitles(channelId)` → `FrameworkTitlesOut`
- UI: `tab=titles` enabled; board + evidence; focus kinds `formula` | `mismatch`

- [ ] **Step 1: Add types + client**

```typescript
export type FrameworkTitlesVideoRow = {
  id: string;
  title: string;
  relative_performance: number | null;
  performance_bucket: string | null;
  formula: string;
  alignment: string;
  archetype: string;
  title_word_count: number | null;
  has_question: boolean;
};

export type FrameworkTitlesColumn = {
  n: number;
  top_formula: string | null;
  top_formula_share: number | null;
  alignment_rate: number | null;
  mismatch_n: number;
  median_title_words: number | null;
  question_rate: number | null;
  videos: FrameworkTitlesVideoRow[];
};

export type FrameworkTitlesOut = {
  channel_id: string;
  formula_version: string;
  cohorts: {
    breakout: FrameworkTitlesColumn;
    normal: FrameworkTitlesColumn;
    under: FrameworkTitlesColumn;
  };
};

// in api object:
frameworksTitles: (id: string) =>
  request<FrameworkTitlesOut>(`/api/channels/${id}/frameworks/titles`),
```

- [ ] **Step 2: Enable tab** — change `["titles", "Titles", true]` → `false`; replace placeholder with `<TitlesPanel channelId={channelId} />`; import panel.

- [ ] **Step 3: Implement `TitlesPanel.tsx`** (board-only mirror of CohortsPanel)

Behavior:
- `useEffect` load `api.frameworksTitles(channelId)`
- Three columns: n, top formula + share, alignment rate, mismatch_n (if >0), median words, question rate
- Empty `n===0` muted “No structured videos”
- Click top formula → focus `{ cohort, kind: "formula", value }`
- Click mismatch_n (when >0) → focus `{ cohort, kind: "mismatch" }`
- Evidence: filter videos; sort Breakout/Normal rel perf desc, Under asc; cap 25; columns title, formula, archetype, alignment, rel perf, bucket
- Optional `boardInsight`: if breakout vs under top_formula differ or |alignment_rate| delta ≥ 0.15, show caption
- Overflow: outer `min-w-0`, `break-words` on titles, scrollable table
- Zero structured: short CTA text to Analyze → Extract structure

- [ ] **Step 4: Manual**

1. Open `/frameworks` → Titles (no “soon”)
2. Willie: Breakout top_formula often `every_level`; alignment_rate high for ladder videos
3. Sketchinance: different formula mix; board renders without overflow at 120% zoom
4. Click formula → evidence rows match

---

### Task 5: Verification + docs touch

**Files:**
- Modify: `.superpowers/sdd/progress.md` (gitignored OK) — 4D task notes
- Optionally: `docs/architecture.md` Phase 4C–4D line → Titles built; `README.md` Phase 4B–4D status if present

- [ ] **Step 1: Run tests**

```bash
cd backend && source .venv/bin/activate
pytest tests/unit/test_title_formulas.py tests/unit/test_titles_board.py tests/integration/test_frameworks_titles.py -v
```

Expected: all PASS

- [ ] **Step 2: Live API**

```bash
# substitute Willie channel UUID from /api/channels
curl -s "http://localhost:8000/api/channels/<willie_id>/frameworks/titles" | python -m json.tool | head -80
```

Expected: `formula_version` title_formula_v1; three cohort keys; Willie breakout often `every_level`

- [ ] **Step 3: Update architecture/README status lines for 4D**

- [ ] **Step 4: Do not start Phase 5 / opportunity engine unless asked**

---

## Spec coverage checklist

| Spec item | Task |
|---|---|
| Formula taxonomy + order | 1 |
| Alignment map | 1 |
| Board metrics | 2–3 |
| Evidence drill-down | 4 |
| Enable Titles tab | 4 |
| GET `/frameworks/titles` | 3 |
| No LLM / no migrations | Global |
| Overflow hardening | 4 |
| Manual Willie/Sketchinance | 4–5 |

## Self-review notes

- `how_to` before `question` covered by unit test `test_how_to_beats_question`
- Reuse `cohort_key_for_bucket` — do not reimplement bucket sets
- Empty cohort: `alignment_rate` / `question_rate` / `top_formula_share` are `None`, not `0.0`
- No Compare mode in TitlesPanel
