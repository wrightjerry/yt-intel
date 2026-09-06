# Phase 5B Thumbnail Inspect Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Thumbnails → Inspect: one Anthropic vision call per stored asset → structured fingerprint in `thumbnail_analyses`, with Analyze enqueue + hybrid 3-pane Inspect UI.

**Architecture:** Mirror Frameworks 4B extract, but as a **separate** job type `analyze_thumbnail` (does not overload `fetch_thumbnail`). Eligibility = current `stored` asset. Vision via extended `ClaudeClient`; closed menus + deterministic `text_density` bands; cache skip on `(image_hash, prompt_version, model)`.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Anthropic Messages API (vision), Next.js, Postgres

**Spec:** `docs/superpowers/specs/2026-09-06-phase5-thumbnail-intelligence-design.md` (5B section only)

## Global Constraints

- One Anthropic vision call per video; provider=`anthropic`; job_type=`analyze_thumbnail`
- Never mutate `thumbnail_assets.image_bytes` or `videos.thumbnail_url`
- Closed menus only; invalid → remap / `other`; `text_density` from word_count bands (not LLM)
- `analysis_version=thumbnail_v1`; `prompt_version=thumbnail_extractor_v1`
- Model: `anthropic_thumbnail_model` or fallback `anthropic_model`
- Skip unless `force` when completed analysis exists for same `(image_hash, prompt_version, model)`
- Enqueue cap 30; Analyze 15 among **stored** missing analysis (prefer like 5A missing-store skip)
- Title included in prompt for `title_thumb_relationship`
- Cohorts tab stays disabled (“Unlocks in 5C”)
- Association ≠ CTR; no opportunity language
- Commits only when the user asks

## File map

| File | Responsibility |
|---|---|
| `backend/app/thumbnails/extract.py` | Taxonomies, prompt, parse/normalize, `text_density_from_words`, constants |
| `backend/app/comments/claude.py` | Add `complete_json_with_image` |
| `backend/app/models/thumbnail.py` | Add `ThumbnailAnalysis` |
| `backend/alembic/versions/010_thumbnail_analyses.py` | Migration |
| `backend/app/thumbnails/pipeline.py` | Analyze enqueue + `analyze_one` + coverage/status extensions |
| `backend/app/config.py` | `anthropic_thumbnail_model`, `stale_thumbnail_analyze_seconds` |
| `backend/app/jobs/worker.py` | Dispatch `analyze_thumbnail` |
| `backend/app/api/routes/thumbnails.py` | analyze + inspect endpoints; extend coverage/videos |
| `backend/app/schemas/__init__.py` | Request/response models |
| `frontend/src/lib/api.ts` | Types + clients |
| `frontend/src/app/thumbnails/page.tsx` | Analyze actions + enable InspectPanel |
| `backend/tests/unit/test_thumbnail_extract.py` | Normalize / density |
| `backend/tests/integration/test_thumbnail_analyze_pipeline.py` | Mock vision → persist → skip |

---

### Task 1: Unit — taxonomies, density, normalize

**Files:**
- Create: `backend/app/thumbnails/extract.py`
- Create: `backend/tests/unit/test_thumbnail_extract.py`

**Interfaces:**
- Produces:
  - `ANALYZE_JOB_TYPE = "analyze_thumbnail"`
  - `ANALYSIS_VERSION = "thumbnail_v1"`
  - `PROMPT_VERSION = "thumbnail_extractor_v1"`
  - Menu frozensets: `SUBJECTS`, `LAYOUTS`, `VISUAL_CONFLICTS`, `EMOTIONS`, `ARCHETYPES`, `TITLE_THUMB_RELATIONSHIPS`
  - `text_density_from_words(word_count: int) -> str`
  - `build_extract_prompt(*, title: str) -> tuple[str, str]`  # system, user text (image separate)
  - `parse_extract_response(text: str) -> dict`
  - `normalize_extract(raw: dict) -> dict` with all persisted fields + derived density

- [ ] **Step 1: Write failing unit tests**

```python
# backend/tests/unit/test_thumbnail_extract.py
from app.thumbnails.extract import (
    normalize_extract,
    parse_extract_response,
    text_density_from_words,
)


def test_text_density_bands():
    assert text_density_from_words(0) == "none"
    assert text_density_from_words(1) == "minimal"
    assert text_density_from_words(2) == "minimal"
    assert text_density_from_words(3) == "moderate"
    assert text_density_from_words(5) == "moderate"
    assert text_density_from_words(6) == "heavy"


def test_normalize_maps_bad_menus_and_derives_density():
    raw = {
        "visible_text": "ONE TWO THREE",
        "text_word_count": 3,
        "text_char_count": 13,
        "numbers_present": True,
        "currency_present": False,
        "percent_present": False,
        "face_present": True,
        "face_count": 1,
        "logo_present": False,
        "brand_count": 0,
        "primary_brands": ["NopeTooLong" * 5],
        "primary_subject": "spaceship",
        "secondary_subjects": ["person", "bogus", "product"],
        "layout": "not_a_layout",
        "split_screen": False,
        "visual_conflict": "comparison",
        "primary_emotion": "curiosity",
        "secondary_emotions": ["shock", "nope", "fear"],
        "primary_archetype": "face_plus_brand",
        "secondary_archetype": None,
        "title_thumb_relationship": "complementary",
        "confidence": 1.5,
        "evidence_notes": "face left, brand right",
    }
    out = normalize_extract(raw)
    assert out["primary_subject"] == "other"
    assert out["secondary_subjects"] == ["person", "product"]
    assert out["layout"] == "other"
    assert out["text_density"] == "moderate"
    assert out["secondary_emotions"] == ["shock"]  # cap 2, drop invalid — max 2 valid: shock only if fear dropped? keep first 2 valid → shock, fear
    assert out["confidence"] == 1.0
    assert len(out["primary_brands"]) <= 5
    assert all(len(b) <= 40 for b in out["primary_brands"])


def test_parse_strips_fence():
    raw = parse_extract_response('```json\n{"visible_text":"HI","text_word_count":1}\n```')
    assert raw["visible_text"] == "HI"
```

Fix secondary_emotions expectation in the test to: after normalize, invalid dropped and list capped at 2 → `["shock", "fear"]`.

- [ ] **Step 2: Run — expect fail**

```bash
cd backend && .venv/bin/pytest tests/unit/test_thumbnail_extract.py -q
```

Expected: import error / module missing

- [ ] **Step 3: Implement `extract.py`**

```python
# backend/app/thumbnails/extract.py
from __future__ import annotations

import json
import re
from typing import Any

ANALYZE_JOB_TYPE = "analyze_thumbnail"
ANALYSIS_VERSION = "thumbnail_v1"
PROMPT_VERSION = "thumbnail_extractor_v1"

SUBJECTS = frozenset({
    "person", "company_logo", "product", "money", "chart", "document",
    "building", "technology", "symbol", "screen", "multiple_objects", "abstract", "other",
})
LAYOUTS = frozenset({
    "single_subject", "subject_plus_text", "subject_plus_logo", "person_plus_brand",
    "split_screen", "before_after", "chart_focused", "collage", "minimalist", "other",
})
VISUAL_CONFLICTS = frozenset({"none", "comparison", "competition", "decline", "transformation", "other"})
EMOTIONS = frozenset({
    "curiosity", "shock", "fear", "mystery", "conflict", "failure",
    "success", "warning", "power", "other",
})
ARCHETYPES = frozenset({
    "face_plus_brand", "logo_plus_crisis", "big_number_object", "before_after",
    "vs_split", "ceo_plus_money", "mystery_object", "document_evidence",
    "chart_financial", "single_familiar_object", "minimal_curiosity", "other",
})
TITLE_THUMB_RELATIONSHIPS = frozenset({
    "duplicate", "complementary", "contrast", "amplification",
    "different_info", "potential_mismatch", "other",
})

_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def text_density_from_words(word_count: int) -> str:
    n = max(0, int(word_count or 0))
    if n == 0:
        return "none"
    if n <= 2:
        return "minimal"
    if n <= 5:
        return "moderate"
    return "heavy"


def build_extract_prompt(*, title: str) -> tuple[str, str]:
    system = (
        "You analyze YouTube video thumbnails for packaging research. "
        "Reply with a single JSON object only (no markdown). "
        "Use only the closed menus provided. Do not invent CTR or performance claims."
    )
    payload = {
        "video_title": title,
        "subjects": sorted(SUBJECTS),
        "layouts": sorted(LAYOUTS),
        "visual_conflicts": sorted(VISUAL_CONFLICTS),
        "emotions": sorted(EMOTIONS),
        "archetypes": sorted(ARCHETYPES),
        "title_thumb_relationships": sorted(TITLE_THUMB_RELATIONSHIPS),
        "schema": {
            "visible_text": "string OCR-ish readable text on thumb",
            "text_word_count": "int",
            "text_char_count": "int",
            "numbers_present": "bool",
            "currency_present": "bool",
            "percent_present": "bool",
            "face_present": "bool",
            "face_count": "int",
            "logo_present": "bool",
            "brand_count": "int",
            "primary_brands": "0-5 short brand strings",
            "primary_subject": "one of subjects",
            "secondary_subjects": "0-2 of subjects",
            "layout": "one of layouts",
            "split_screen": "bool",
            "visual_conflict": "one of visual_conflicts",
            "primary_emotion": "one of emotions",
            "secondary_emotions": "0-2 of emotions",
            "primary_archetype": "one of archetypes",
            "secondary_archetype": "nullable archetype",
            "title_thumb_relationship": "one of title_thumb_relationships",
            "confidence": "0-1 float",
            "evidence_notes": "short string",
        },
    }
    user = (
        "Inspect the attached thumbnail image with this video title and menus. "
        "Return JSON matching schema.\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    return system, user


def parse_extract_response(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    m = _JSON_FENCE.search(raw)
    if m:
        raw = m.group(1).strip()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("extract response must be a JSON object")
    return data


def _menu(val: Any, allowed: frozenset[str], default: str = "other") -> str:
    s = str(val or "").strip()
    return s if s in allowed else default


def _menu_list(val: Any, allowed: frozenset[str], *, cap: int) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for x in val:
        s = str(x or "").strip()
        if s in allowed and s not in out:
            out.append(s)
        if len(out) >= cap:
            break
    return out


def _brands(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for x in val:
        s = str(x or "").strip()[:40]
        if s and s not in out:
            out.append(s)
        if len(out) >= 5:
            break
    return out


def normalize_extract(raw: dict[str, Any]) -> dict[str, Any]:
    words = int(raw.get("text_word_count") or 0)
    chars = int(raw.get("text_char_count") or 0)
    face_count = max(0, int(raw.get("face_count") or 0))
    brand_count = max(0, int(raw.get("brand_count") or 0))
    conf = float(raw.get("confidence") or 0)
    conf = max(0.0, min(1.0, conf))
    sec_arch = raw.get("secondary_archetype")
    secondary_archetype = None
    if sec_arch is not None and str(sec_arch).strip():
        secondary_archetype = _menu(sec_arch, ARCHETYPES)
    return {
        "visible_text": str(raw.get("visible_text") or "")[:2000],
        "text_word_count": max(0, words),
        "text_char_count": max(0, chars),
        "text_density": text_density_from_words(words),
        "numbers_present": bool(raw.get("numbers_present")),
        "currency_present": bool(raw.get("currency_present")),
        "percent_present": bool(raw.get("percent_present")),
        "face_present": bool(raw.get("face_present")),
        "face_count": face_count,
        "logo_present": bool(raw.get("logo_present")),
        "brand_count": brand_count,
        "primary_brands": _brands(raw.get("primary_brands")),
        "primary_subject": _menu(raw.get("primary_subject"), SUBJECTS),
        "secondary_subjects": _menu_list(raw.get("secondary_subjects"), SUBJECTS, cap=2),
        "layout": _menu(raw.get("layout"), LAYOUTS),
        "split_screen": bool(raw.get("split_screen")),
        "visual_conflict": _menu(raw.get("visual_conflict"), VISUAL_CONFLICTS, default="none"),
        "primary_emotion": _menu(raw.get("primary_emotion"), EMOTIONS),
        "secondary_emotions": _menu_list(raw.get("secondary_emotions"), EMOTIONS, cap=2),
        "primary_archetype": _menu(raw.get("primary_archetype"), ARCHETYPES),
        "secondary_archetype": secondary_archetype,
        "title_thumb_relationship": _menu(raw.get("title_thumb_relationship"), TITLE_THUMB_RELATIONSHIPS),
        "confidence": conf,
        "evidence_notes": str(raw.get("evidence_notes") or "")[:1000],
    }
```

- [ ] **Step 4: Run tests — expect pass**

```bash
cd backend && .venv/bin/pytest tests/unit/test_thumbnail_extract.py -q
```

---

### Task 2: Claude vision helper

**Files:**
- Modify: `backend/app/comments/claude.py`
- Modify: `backend/tests/unit/test_thumbnail_extract.py` (optional tiny media_type helper test) OR add `media_type_for_format` in `extract.py` and unit-test it

**Interfaces:**
- Produces: `ClaudeClient.complete_json_with_image(*, system, user, model, image_bytes, media_type) -> tuple[str, dict[str, int]]`
- Produces: `media_type_for_format(file_format: str) -> str` in `extract.py`

- [ ] **Step 1: Add media_type helper to extract.py + test**

```python
def media_type_for_format(file_format: str) -> str:
    f = (file_format or "").lower().strip()
    if f in {"jpg", "jpeg"}:
        return "image/jpeg"
    if f == "png":
        return "image/png"
    if f == "webp":
        return "image/webp"
    if f == "gif":
        return "image/gif"
    return "image/jpeg"
```

- [ ] **Step 2: Extend ClaudeClient**

```python
import base64

def complete_json_with_image(
    self,
    *,
    system: str,
    user: str,
    model: str,
    image_bytes: bytes,
    media_type: str,
) -> tuple[str, dict[str, int]]:
    if not self.api_key:
        raise ClaudeError("ANTHROPIC_API_KEY is not set")
    b64 = base64.standard_b64encode(image_bytes).decode("ascii")
    response = self._http.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 4096,
            "system": system,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": b64,
                            },
                        },
                        {"type": "text", "text": user},
                    ],
                }
            ],
        },
    )
    if response.status_code >= 400:
        raise ClaudeError(f"Claude HTTP {response.status_code}: {response.text[:400]}")
    data = response.json()
    parts = data.get("content") or []
    text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict))
    usage = data.get("usage") or {}
    return text, {
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
    }
```

Also extend `ClaudeCompleter` Protocol with optional method, or define a separate `ClaudeVisionCompleter` Protocol in `thumbnails/pipeline.py` to avoid breaking text-only mocks.

```python
class ClaudeVisionCompleter(Protocol):
    def complete_json_with_image(
        self, *, system: str, user: str, model: str, image_bytes: bytes, media_type: str
    ) -> tuple[str, dict[str, int]]: ...
```

- [ ] **Step 3: Unit test media_type; no live API call**

---

### Task 3: Model + migration 010

**Files:**
- Modify: `backend/app/models/thumbnail.py` — add `ThumbnailAnalysis`
- Modify: `backend/app/models/__init__.py` — export
- Create: `backend/alembic/versions/010_thumbnail_analyses.py`

**Interfaces:**
- Produces: `ThumbnailAnalysis` mapped to `thumbnail_analyses`
- Unique lookup identity: index on `(image_hash, prompt_version, model)` (not unique if we want history of failed attempts — use query for latest `status=completed`; allow multiple rows)

- [ ] **Step 1: Add model**

```python
class ThumbnailAnalysis(Base, TimestampMixin):
    __tablename__ = "thumbnail_analyses"
    __table_args__ = (
        Index("ix_thumbnail_analyses_channel_id", "channel_id"),
        Index("ix_thumbnail_analyses_video_id", "video_id"),
        Index("ix_thumbnail_analyses_asset_id", "asset_id"),
        Index(
            "ix_thumbnail_analyses_cache",
            "image_hash",
            "prompt_version",
            "model",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    video_id: Mapped[str] = mapped_column(String(36), ForeignKey("videos.id"), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(36), ForeignKey("channels.id"), nullable=False)
    asset_id: Mapped[str] = mapped_column(String(36), ForeignKey("thumbnail_assets.id"), nullable=False)
    image_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    analysis_version: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    visible_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    text_word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_density: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    numbers_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    currency_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    percent_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    face_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    face_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    logo_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    brand_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    primary_brands_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    primary_subject: Mapped[str] = mapped_column(String(64), nullable=False)
    secondary_subjects_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    layout: Mapped[str] = mapped_column(String(64), nullable=False)
    split_screen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    visual_conflict: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_emotion: Mapped[str] = mapped_column(String(64), nullable=False)
    secondary_emotions_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    primary_archetype: Mapped[str] = mapped_column(String(64), nullable=False)
    secondary_archetype: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title_thumb_relationship: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
```

Import `Float`, `TimestampMixin` as needed.

- [ ] **Step 2: Alembic `010_thumbnail_analyses.py`** with `down_revision = "009_thumbnail_assets"` creating the table matching the model.

- [ ] **Step 3: Export from `models/__init__.py`**

- [ ] **Step 4: Run migration**

```bash
cd backend && .venv/bin/alembic upgrade head
```

---

### Task 4: Analyze pipeline

**Files:**
- Modify: `backend/app/thumbnails/pipeline.py`
- Modify: `backend/app/config.py` — add settings
- Modify: `backend/app/jobs/worker.py` — dispatch + stale reclaim

**Interfaces:**
- Consumes: `current_asset`, `ThumbnailAnalysis`, `extract.*`, `ClaudeVisionCompleter`, `estimate_cost_usd` from `comments.classify_pipeline`
- Produces:
  - `thumbnail_model(settings) -> str`
  - `completed_analysis_for_hash(db, image_hash, prompt_version, model) -> ThumbnailAnalysis | None`
  - `list_stored_videos(db, channel_id) -> list[Video]`  # eligible long_form with current stored asset
  - `enqueue_analyze_job(db, video, *, force=False) -> IngestionJob | None`
  - `enqueue_analyze_for_videos(db, channel_id, video_ids, *, force=False) -> list[IngestionJob]`
  - `analyze_cohort15_video_ids(db, channel_id) -> list[str]`  # stored + missing analysis
  - `analyze_one(db, job, *, client: ClaudeVisionCompleter) -> None`
  - Extend `coverage_for_channel` with `analyzed`
  - Extend `ui_asset_status` → include `analyzed` when analysis matches current asset hash + prompt + model

**Critical enqueue rules:**
1. Require current stored asset
2. Skip if open `analyze_thumbnail` job for youtube id
3. Skip unless force if completed analysis for asset.hash + PROMPT_VERSION + model
4. Cap 30
5. Analyze 15: among stored without matching analysis, balance buckets via `pick_cohort15`

**Worker `analyze_one`:**
1. Load video by `input_ref`; load `current_asset`
2. If no asset → fail job
3. If not force and completed analysis for hash → skip completed
4. Else vision call → parse → normalize → insert `ThumbnailAnalysis` status=completed; tokens/cost; optional ProviderRun if pattern used elsewhere for anthropic
5. On error → analysis row status=failed optional OR only fail job (prefer fail job + optional failed analysis row with error)

Reuse cost: `from app.comments.classify_pipeline import estimate_cost_usd`

```python
def thumbnail_model(settings: Settings | None = None) -> str:
    s = settings or get_settings()
    return (s.anthropic_thumbnail_model or "").strip() or s.anthropic_model
```

Config adds:
```python
anthropic_thumbnail_model: str = ""
stale_thumbnail_analyze_seconds: int = 3600
```

Worker:
```python
reclaim_stale_jobs(db, settings.stale_thumbnail_analyze_seconds, job_type="analyze_thumbnail")
# ...
elif job.job_type == "analyze_thumbnail":
    from app.comments.claude import ClaudeClient
    client = ClaudeClient()
    try:
        analyze_thumbnail(db, job, client=client)  # alias analyze_one
    finally:
        client.close()
```

Import `analyze_one as analyze_thumbnail` from pipeline.

Also update `list_jobs` / clear to include both `fetch_thumbnail` and `analyze_thumbnail` (mirror frameworks if they share queue UI — on Thumbnails page show both job types filtered by OR).

Check existing `list_jobs` / `clear_settled_jobs` in pipeline — extend job_type filter to both types:

```python
JOB_TYPES = (JOB_TYPE, ANALYZE_JOB_TYPE)  # fetch + analyze
```

- [ ] **Step 1: Implement helpers + enqueue + analyze_one**
- [ ] **Step 2: Wire config + worker**
- [ ] **Step 3: Smoke with unit-level mock in next task’s integration test**

---

### Task 5: API + schemas

**Files:**
- Modify: `backend/app/api/routes/thumbnails.py`
- Modify: `backend/app/schemas/__init__.py`

**Endpoints:**
1. Extend coverage response: add `analyzed: int`
2. Extend videos rows: `analysis_status` (`missing`|`stored`|`analyzed`|job statuses), keep asset fields
3. `POST /channels/{id}/thumbnails/analyze` — body `{ mode: selected|cohort15, video_ids?, force? }` — require `anthropic_api_key`
4. `GET /channels/{id}/thumbnails/inspect/videos` — list for left pane (eligible long_form; statuses)
5. `GET /channels/{id}/thumbnails/inspect?video_id=` — asset meta + analysis fields + video title/perf + image URL path

Jobs list already exists — ensure it returns both job types.

```python
class ThumbnailAnalyzeRequest(BaseModel):
    mode: str = Field(default="selected", description="selected | cohort15")
    video_ids: list[str] | None = None
    force: bool = False
```

Inspect detail should JSON-decode brand/subject/emotion lists.

- [ ] **Step 1: Schemas**
- [ ] **Step 2: Routes**
- [ ] **Step 3: Manual curl coverage after migration** (no LLM yet)

---

### Task 6: Frontend — Analyze + Inspect

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/app/thumbnails/page.tsx`
- Optional Create: `frontend/src/app/thumbnails/InspectPanel.tsx` if page grows too large

**Acquire tab additions:**
- Coverage chip for `analyzed`
- Buttons: **Analyze selected**, **Analyze 15** (stored missing analysis)
- Queue already polls — ensure analyze jobs appear (same jobs endpoint)

**Inspect tab:**
- Set `soon: false` for inspect
- 3-pane mirror of Frameworks `StructurePanel`:
  - Left: cohort filter + list (`inspect/videos`) with status
  - Center: `<img src={api.thumbnailAssetImageUrl(...)} />` + visible text / numbers / brands / layout · subject · archetype chips
  - Right: emotion, conflict, face/logo, title↔thumb, confidence, evidence, model · cost
- Empty states: no stored → “Acquire first”; stored but not analyzed → “Run Analyze”

**api.ts:**
```typescript
analyzeThumbnails: (id, body: { mode: string; video_ids?: string[]; force?: boolean }) => ...
thumbnailsInspectVideos: (id) => ...
thumbnailsInspect: (id, videoId) => ...
```

Types for coverage `analyzed`, inspect detail.

- [ ] **Step 1: api.ts**
- [ ] **Step 2: Acquire analyze buttons + coverage**
- [ ] **Step 3: InspectPanel**
- [ ] **Step 4: Manual UI check (mock later / live if key set)**

---

### Task 7: Integration test + README

**Files:**
- Create: `backend/tests/integration/test_thumbnail_analyze_pipeline.py`
- Modify: `README.md` — short Thumbnails Analyze/Inspect note
- Modify: `.superpowers/sdd/progress.md` — Phase 5B checklist

**Integration flow (mirror content structure test):**
1. Setup channel + video + store asset via `fetch_one` with mock httpx (or insert `ThumbnailAsset` row directly)
2. Mock vision client returning valid JSON
3. `enqueue_analyze_for_videos` → `analyze_one` → one `ThumbnailAnalysis` completed
4. Second enqueue without force → `[]`
5. Force → new completed row (or update — prefer **insert new** completed row; skip looks up any completed for hash+prompt+model so second force still “succeeds” but may duplicate — **spec: skip on cache key**. On force, re-call and insert another completed row; skip check bypassed. OK.)

```python
class FakeVision:
    def complete_json_with_image(self, **kwargs):
        payload = {
            "visible_text": "BUY",
            "text_word_count": 1,
            "text_char_count": 3,
            "numbers_present": False,
            "currency_present": False,
            "percent_present": False,
            "face_present": False,
            "face_count": 0,
            "logo_present": True,
            "brand_count": 1,
            "primary_brands": ["ACME"],
            "primary_subject": "company_logo",
            "secondary_subjects": [],
            "layout": "subject_plus_logo",
            "split_screen": False,
            "visual_conflict": "none",
            "primary_emotion": "curiosity",
            "secondary_emotions": [],
            "primary_archetype": "minimal_curiosity",
            "secondary_archetype": None,
            "title_thumb_relationship": "complementary",
            "confidence": 0.8,
            "evidence_notes": "logo center",
        }
        return json.dumps(payload), {"input_tokens": 10, "output_tokens": 20}
```

- [ ] **Step 1: Write integration test**
- [ ] **Step 2: Run**

```bash
cd backend && .venv/bin/pytest tests/unit/test_thumbnail_extract.py tests/integration/test_thumbnail_analyze_pipeline.py -q
```

- [ ] **Step 3: Update README + progress.md**

- [ ] **Step 4: Manual Willie** — Analyze 15 on hotspot-not-required (vision uses Postgres bytes); Inspect shows fields; second Analyze 15 enqueues 0; Cohorts still soon

---

## Self-review vs spec

| Spec requirement | Task |
|---|---|
| One vision call / closed menus / title in prompt | 1, 4 |
| `thumbnail_analyses` columns + density bands | 1, 3 |
| Cache skip hash+prompt+model | 4, 7 |
| Job `analyze_thumbnail` separate | 4, 5 |
| Analyze selected / 15, cap 30 | 4, 5, 6 |
| Coverage analyzed + Inspect 3-pane | 5, 6 |
| Cohorts still locked | 6 |
| Unit + integration mocked vision | 1, 7 |
| No famous-person / OCR boxes / cohort aggregates | out of scope |

**Placeholders:** none intentional.  
**Type consistency:** `ANALYZE_JOB_TYPE`, `PROMPT_VERSION`, `normalize_extract` keys match model columns (`*_json` for lists).

---

## What’s next (not this plan)

Phase **5C** Cohorts board — deterministic aggregates, no new LLM.
