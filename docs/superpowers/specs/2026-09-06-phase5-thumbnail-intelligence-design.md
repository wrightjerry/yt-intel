# Phase 5 — Thumbnail Intelligence (hybrid design)

Date: 2026-09-06  
Status: approved — implement via 5A → 5B → 5C plans  
Parent: Phase 4 complete (4A–4D) · Approach 1: **5A acquire → 5B extract → 5C cohorts**  
Analogy: Phase 4 Frameworks (Analyze → Structure → Cohorts); Phase 5 is the visual packaging twin.

## Goal

Answer:

> **How are videos visually packaged, and which thumbnail characteristics are associated with breakout vs normal vs under performance?**

Using **channel-relative public performance** only. Never claim CTR, impressions, or causation.

## Locked product decisions (whole phase)

| Decision | Choice |
|---|---|
| Scope | Hybrid thin (not full master checklist 5.1–5.45) |
| Slice order | **5A** acquire → **5B** vision extract → **5C** title↔thumb aggregates + cohort board |
| Nav | New **Thumbnails** → `/thumbnails` (sibling of Frameworks) |
| Tabs | **Acquire** \| **Inspect** \| **Cohorts** (enable as each slice ships) |
| Image storage | **Postgres `BYTEA`** on `thumbnail_assets` — not local disk, not S3 |
| Fact vs derived | `videos.thumbnail_url` stays YouTube CDN fact; assets + analyses are derived |
| Performance join | Same Phase 1 buckets as Frameworks (`video_performance_metrics`) |
| Out of hybrid Phase 5 | Opportunity language, cross-channel boards, evolution timeline UI, famous-person ID, Topic×Thumb×Framework, Phase 3 audience join, full video “product” mega-panel |

## Hard rules

- Association ≠ causation; UI copy must not invent CTR.
- Never overwrite original image bytes with AI-modified pixels.
- Cache key for vision: `image_hash` + `model` + `prompt_version`.
- Evidence must drill to real stored thumbnails.
- Prefer within-channel relative performance (cohort board is per-channel).
- Show `n` on every aggregate; do not invent trends from empty cohorts.

---

# 5A — Acquire (spine)

## Goal

Download and preserve original thumbnail bytes in Postgres, hashed and versioned, with an Acquire UI. No vision LLM.

## Eligibility

A video is eligible when all are true:

1. `content_format == long_form`
2. `videos.thumbnail_url` is non-null
3. No open `fetch_thumbnail` job (`pending` / `running` / `retrying`) for that video

Transcript / Phase 4 structure are **not** required.

## Data model — `thumbnail_assets` (append-only)

| Column | Notes |
|---|---|
| id | UUID |
| video_id | FK videos |
| channel_id | FK channels (denormalized) |
| source_url | URL actually fetched |
| image_bytes | `BYTEA` — original bytes |
| width / height | ints |
| file_format | e.g. `jpeg`, `webp`, `png` |
| file_size | bytes length |
| image_hash | SHA-256 hex of `image_bytes` |
| retrieved_at | timestamptz |
| source | `youtube_cdn` |
| status | `stored` \| `failed` \| `unavailable` |
| error | text nullable |
| is_current | bool — at most one `true` per video among `stored` rows |
| version | int, increasing per video |
| created_at | |

**Rules:**

- Same hash as current stored asset → **skip** (no new row).
- Different hash → insert new row `is_current=true`, `version=n+1`; set prior current `is_current=false` (retain old bytes).
- Failed / unavailable does not delete a prior current asset.
- Never store analysis fields on this table.

## Jobs

- Job type: **`fetch_thumbnail`**
- `input_ref` = `youtube_video_id`
- Provider: `internal`
- Enqueue cap: **30**
- Modes: selected IDs; **Acquire 15** = 5 breakout/strong + 5 normal + 5 under among eligible (or fewer)
- Settled clear: completed/failed → cleared (Thumbnails queue only)
- Stale reclaim: `stale_thumbnail_fetch_seconds` (start **3600**)

### Worker

1. Load video; require `thumbnail_url`
2. HTTP GET `thumbnail_url`; on 404/empty, try quality-ladder fallbacks for that YouTube id (`maxresdefault` → `sddefault` → `hqdefault` → `mqdefault` → `default`) before `unavailable`
3. Hash bytes; if matches current stored → skip
4. Else insert new `thumbnail_assets` row (dims via image header parse), mark current
5. One video failure does not block others

## API (sketch)

- `GET /api/channels/{id}/thumbnails/coverage`
- `GET /api/channels/{id}/thumbnails/videos`
- `GET /api/channels/{id}/thumbnails/jobs?limit=`
- `POST /api/channels/{id}/thumbnails/acquire` — `{ video_ids?, mode: selected|cohort15 }`
- `POST /api/channels/{id}/thumbnails/jobs/clear`
- `GET /api/channels/{id}/thumbnails/assets/{asset_id}/image` — stream `image_bytes` with correct `Content-Type`

## Frontend (5A)

- Nav link **Thumbnails**
- Acquire tab: coverage strip, select table (title, rel perf, bucket, asset status, dims), **show stored image** when available (CDN img only as pre-acquire fallback), Acquire selected / Acquire 15 / Clear
- Inspect + Cohorts visible but disabled (“Unlocks in 5B/5C”)

## Explicitly out of 5A

Vision/OCR, archetypes, title↔thumb, cohort metrics, history timeline UI, local/S3 files.

## 5A acceptance

1. Thumbnails nav + Acquire works for a channel with long-form + `thumbnail_url`
2. Bytes + hash + dims in Postgres; `videos.thumbnail_url` unchanged
3. Re-acquire unchanged image → skip
4. Hash change → new version; prior retained
5. CDN fallback / unavailable does not kill the batch
6. Inspect/Cohorts not claiming readiness

---

# 5B — Inspect (vision extract)

## Goal

One vision call per current asset → structured fingerprint + evidence. Ship **Inspect** tab (hybrid 3-pane twin of Frameworks Structure).

## Eligibility & UI statuses

Eligible to analyze: current asset `status=stored` + no open `analyze_thumbnail` job.

| UI status | Meaning |
|---|---|
| `missing` | Eligible long-form but no stored asset |
| `stored` | Current asset stored; no analysis for current prompt/model |
| `analyzed` | `thumbnail_analyses` row for current asset hash + prompt + model |
| `pending` / `running` / `failed` | Job / analysis in flight or error |

## Locked product decisions

| Decision | Choice |
|---|---|
| LLM shape | **One Anthropic vision call per video** |
| Model | `ANTHROPIC_THUMBNAIL_MODEL` or fallback `ANTHROPIC_MODEL` |
| Prompt | `thumbnail_extractor_v1` |
| Analysis version | `thumbnail_v1` |
| Title in prompt | Yes — needed for relationship field |
| Taxonomy | Closed menus below; invalid → remap / `other` |

## Data model — `thumbnail_analyses`

| Column | Notes |
|---|---|
| id | UUID |
| video_id / channel_id / asset_id | FKs |
| image_hash | from asset (cache identity) |
| analysis_version / prompt_version / model | |
| status | `completed` \| `failed` |
| input_tokens / output_tokens / cost_usd | |
| visible_text | string |
| text_word_count / text_char_count | ints |
| text_density | `none` \| `minimal` \| `moderate` \| `heavy` — **derived from word_count bands**, not free LLM score |
| numbers_present / currency_present / percent_present | bools |
| face_present / face_count | bool / int |
| logo_present / brand_count | bool / int |
| primary_brands | JSON string[] (cap count/length) |
| primary_subject | subject menu |
| secondary_subjects | JSON ⊆ subject menu |
| layout | layout menu |
| split_screen | bool |
| visual_conflict | conflict menu |
| primary_emotion | emotion menu |
| secondary_emotions | JSON 0–2 from emotion menu |
| primary_archetype | archetype menu |
| secondary_archetype | nullable menu |
| title_thumb_relationship | relationship menu (see below) |
| confidence | float 0–1 |
| evidence_notes | short text |
| raw_json | optional |
| error | nullable |
| created_at / updated_at | |

**Cache / skip:** completed analysis exists for same `(image_hash, prompt_version, model)` → skip. New asset hash requires new analysis; prior analysis rows retained.

**Text density bands (deterministic):**

| word_count | density |
|---|---|
| 0 | `none` |
| 1–2 | `minimal` |
| 3–5 | `moderate` |
| 6+ | `heavy` |

## Tight taxonomies (`thumbnail_extractor_v1`)

**Subjects** (primary + 0–2 secondary):  
`person` · `company_logo` · `product` · `money` · `chart` · `document` · `building` · `technology` · `symbol` · `screen` · `multiple_objects` · `abstract` · `other`

**Layouts:**  
`single_subject` · `subject_plus_text` · `subject_plus_logo` · `person_plus_brand` · `split_screen` · `before_after` · `chart_focused` · `collage` · `minimalist` · `other`

**Visual conflict:**  
`none` · `comparison` · `competition` · `decline` · `transformation` · `other`

**Emotions** (primary + up to 2 secondary):  
`curiosity` · `shock` · `fear` · `mystery` · `conflict` · `failure` · `success` · `warning` · `power` · `other`

**Archetypes:**  
`face_plus_brand` · `logo_plus_crisis` · `big_number_object` · `before_after` · `vs_split` · `ceo_plus_money` · `mystery_object` · `document_evidence` · `chart_financial` · `single_familiar_object` · `minimal_curiosity` · `other`

**Title↔thumbnail relationship** (in same 5B call):  
`duplicate` · `complementary` · `contrast` · `amplification` · `different_info` · `potential_mismatch` · `other`

## Jobs

- Job type: **`analyze_thumbnail`** (separate from `fetch_thumbnail`)
- Provider: `anthropic`
- Enqueue: Analyze selected / Analyze 15 among **stored** assets; cap 30
- Stale reclaim: `stale_thumbnail_analyze_seconds` (start **3600**)

### Worker

1. Load current stored asset + video title  
2. If analysis exists for hash + prompt + model → skip  
3. Else vision call with image bytes + title + closed menus → validate JSON → upsert analysis + cost  
4. Derive `text_density` from word_count; coerce menus  
5. One failure does not block others  

## API (sketch)

- Extend coverage/videos with `stored` / `analyzed` counts and per-row status  
- `POST /api/channels/{id}/thumbnails/analyze` — `{ video_ids?, mode: selected|cohort15, force? }`  
- `GET /api/channels/{id}/thumbnails/inspect?video_id=` — asset meta + analysis + video perf  
- `GET /api/channels/{id}/thumbnails/inspect/videos` — list for left pane  

## Frontend — Inspect tab

Hybrid 3-pane:

1. **Left** — cohort filter; videos with asset/analysis status; select one  
2. **Center** — streamed stored image; visible text / number / brand chips; layout · subject · archetype  
3. **Right** — emotion, conflict, face/logo flags, title↔thumb relationship, confidence, evidence notes, model · cost  

## Explicitly out of 5B

Famous-person identity, pixel OCR boxes / text_area_%, free LLM complexity score, cohort aggregates, Framework×thumb joins, evolution UI, curiosity-source / content-alignment enums beyond relationship.

## 5B acceptance

1. Analyze on stored assets fills `thumbnail_analyses`  
2. Labels only from menus; density from word bands  
3. Hash + model + prompt skip works  
4. Inspect shows Postgres-served image + structured fields + relationship  
5. Cohorts tab still “soon”  
6. Unit + integration with mocked vision client  

---

# 5C — Cohorts (board)

## Goal

Channel-level Breakout / Normal / Under comparison of visual features + title↔thumb patterns. **No new LLM.**

## Locked product decisions

| Decision | Choice |
|---|---|
| UI | Thumbnails → **Cohorts** (enable; remove “soon”) |
| Modes | **Board only** (no A/B Compare — Inspect covers single-video deep dive) |
| Buckets | Breakout = `strong`∪`major_outlier`∪`breakout`; Normal = `normal`; Under = `underperformer`∪`severe_underperformer` |
| Population | Long-form + current **stored** asset + **analyzed** for current prompt/model |
| Compute | Deterministic aggregates from `thumbnail_analyses` + `video_performance_metrics` |
| Persistence | **No new tables** |
| Evidence | Click metric → rows + thumbnail images |
| Overlap | Deterministic Jaccard(tokens(title), tokens(visible_text)); empty text → `0` |

Reuse `cohort_key_for_bucket` / `median` / `mode_with_share` from `app/content/cohorts.py` (or shared module) — do not fork bucket logic.

## Board metrics (per cohort column)

| Metric | Definition |
|---|---|
| `n` | Count analyzed in cohort |
| `face_rate` | share `face_present` |
| `logo_rate` | share `logo_present` |
| `number_rate` | share `numbers_present` |
| `currency_rate` | share `currency_present` |
| `median_text_words` | median `text_word_count` |
| `top_text_density` + share | mode of density |
| `top_archetype` + share | mode of `primary_archetype` |
| `top_layout` + share | mode of `layout` |
| `top_emotion` + share | mode of `primary_emotion` |
| `conflict_rate` | share `visual_conflict != none` |
| `top_title_rel` + share | mode of `title_thumb_relationship` |
| `median_overlap` | median overlap_score |

Empty cohort (`n=0`): muted empty state — do not invent zero rates that look like data.

## API

`GET /api/channels/{id}/thumbnails/cohorts` — board payload with `prompt_version`, three cohort columns, lightweight `videos[]` for evidence (include fields needed client-side + asset_id for image).

## Frontend

Three columns + evidence table (thumbnails visible). Association-only helper copy. Optional deep-link `?tab=inspect&video=`.

## Explicitly out of 5C

Cross-channel board, evolution timeline, public-figure ID, Topic×Thumb×Framework, Phase 3 join, opportunity copy, formal significance tests beyond showing `n`, video-page mega deep dive.

## 5C acceptance

1. Cohorts tab live with measured rates and `n`  
2. Evidence lists matching videos with images  
3. No new Anthropic spend  
4. Spot-check matches Willie/Sketchinance manual sample  
5. No overflow regressions at 120% zoom  

---

# Hybrid Phase 5 completion gate

Declare hybrid Phase 5 complete when:

1. We reliably know what is visually present (menus + evidence notes + stored image).  
2. Thumbnails are consistent structured features.  
3. Title and thumbnail relationship is captured (5B) with overlap (5C).  
4. Breakout / normal / under compared via channel-relative performance.  
5. Major board conclusions drill to real thumbnails and video rows.  

## Deferred (not blockers for Phase 6 start)

- Thumbnail evolution timeline UI (versions already retained in 5A)  
- Famous / public-figure identity  
- Pixel OCR / text area %  
- Familiarity × novelty brand tiers  
- Topic × Thumbnail × Framework multivariate boards  
- Cross-channel visual patterns (Phase 6)  
- Full video deep-dive “content product” panel  
- Opportunity / “make this video” (Phase 7)  

## Config

```text
THUMBNAIL_ANALYSIS_VERSION=thumbnail_v1
THUMBNAIL_PROMPT_VERSION=thumbnail_extractor_v1
ANTHROPIC_THUMBNAIL_MODEL=   # optional; else ANTHROPIC_MODEL
# stale_thumbnail_fetch_seconds / stale_thumbnail_analyze_seconds — app settings
```

## Implementation order

1. Spec approved → implementation **plan for 5A only** first  
2. 5A ship + sign-off → plan + ship 5B  
3. 5B sign-off → plan + ship 5C  
4. Hybrid gate checklist → Phase 5 done; Phase 6 only when asked  

## Design self-review

- No TBD placeholders for core 5A–5C behavior.  
- Storage choice aligned with Postgres-first stack (BYTEA, not local disk).  
- Job types split (`fetch_thumbnail` vs `analyze_thumbnail`) avoid overloading like content chunks/structure stages.  
- Title↔thumb relationship lives in 5B call so 5C stays deterministic (matches 4C/4D pattern).  
- Master checklist extras explicitly deferred — same discipline as Phase 4 hybrid vs master.  
- Scope fits three sequential implementation plans, not one mega-PR.  
