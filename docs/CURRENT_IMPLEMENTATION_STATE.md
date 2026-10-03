# YOUTUBE SYSTEM — CURRENT IMPLEMENTATION STATE (PHASES 1–7)

> **Audit date:** 2026-09-23  
> **Mode:** Read-only inspection of the repository. Trust **code** over docs/plans when they disagree.  
> **Root:** `yt-intel/`

---

## 1. Executive Summary

**yt-intel** is a multi-tenant YouTube competitive-intelligence product for finance/business documentary channels. Phases **1–7 are implemented in code** as a FastAPI + Next.js + Postgres stack with an **in-process job worker** (not Celery). The system ingests manually added competitor channels, builds transcripts/comments/content/thumbnail analyses, aggregates cross-channel market signals, and **deterministically generates/scores opportunity candidates from Phase 6 demand themes and framework patterns**.

**Critical architectural truth for the next AI:** Phase 7 opportunity ideas still come primarily from **audience demand themes and framework patterns** over tracked channels, plus **Discovery V1** (YouTube search + optional DataForSEO) folded into recompute. Phase **8A** is implemented: `ProductionProject` research → sources/claims/creative brief/story architecture via **OpenAI gpt-4.1**; Approve for Script unlocks later 8B. Script/voice/Remotion/upload remain **not built**.

**Doc vs code:** `README.md` correctly marks Phases 1–7 Done, but Phase 7A’s “No fit scores” line is **stale** (7B columns exist). `docs/architecture.md` is reported stale vs README (trust code). `docs/opportunity-scoring.md` claims evidence “must point at video IDs”; generator evidence is themes/clusters/patterns only.

---

## 2. Technology Stack

| Layer | Actual |
|-------|--------|
| Primary languages | Python (backend), TypeScript/TSX (frontend) |
| Backend | FastAPI (`backend/app/main.py`), Pydantic settings (`config.py`), SQLAlchemy ORM |
| Frontend | Next.js App Router (`frontend/src/app`) |
| Database | Postgres 16 via `pgvector/pgvector:pg16` (`docker-compose.yml`, port **5433**) |
| ORM / migrations | SQLAlchemy 2 + Alembic (`backend/alembic/versions/001`–`019`) |
| Vector | Extension `vector` created in `001_phase1.py`; **app stores embeddings as JSONB**, not native `vector` columns (`models/demand.py`) |
| Task queue | Postgres `ingestion_jobs` + in-process threaded poller (`jobs/worker.py`); **no Celery/Redis/cron** |
| Scheduler | **NOT FOUND** (no beat, no GitHub Actions under `.github/`) |
| Storage | Postgres BYTEA for thumbnails; no S3 abstraction |
| AI | Anthropic Claude (classify, structure, vision); Voyage embeddings; **OpenAI gpt-4.1 for Phase 8A production** |
| External APIs | YouTube Data API v3; Apify (transcripts); DataForSEO (discovery + optional 8A news) |
| Auth | Supabase JWT (`auth/deps.py`); `AUTH_DISABLED` local mode |
| Deploy | `backend/railway.toml` + `backend/Dockerfile`; compose is DB-only |
| Tests | pytest (~**242** backend tests); frontend: 1 file / 4 cases |

---

## 3. Repository Architecture

### Concise tree (important paths only)

```
yt-intel/
├── README.md
├── .env.example
├── docker-compose.yml          # Postgres pgvector only
├── docs/                       # architecture, metrics, opportunity-scoring, this audit, superpowers specs/plans
├── frontend/
│   └── src/app/(app)/          # Competitors, transcripts, audience, frameworks, thumbnails, market, opportunities
│       channels/[id], videos/[id], login/
└── backend/
    ├── pyproject.toml
    ├── railway.toml, Dockerfile
    ├── alembic/versions/       # 001–017
    ├── scripts/                # supabase schema bootstrap SQL
    ├── tests/{unit,integration,fixtures}/
    └── app/
        ├── main.py             # API + starts worker
        ├── config.py
        ├── jobs/worker.py
        ├── api/routes/         # channels, comments, frameworks, thumbnails, market, opportunities
        ├── models/             # all ORM tables
        ├── ingestion/, transcripts/, comments/, content/, thumbnails/, market/, opportunity/
        ├── services/youtube/
        ├── metrics/, auth/, channels/, db/
```

### Entry points

| Entry | Path | Started by | Does | Depends on |
|-------|------|------------|------|------------|
| API server | `backend/app/main.py` | `uvicorn app.main:app` | HTTP `/api/*`, CORS, OpenAPI | Postgres, optional API keys |
| Job worker | `backend/app/jobs/worker.py` | FastAPI startup | Poll/claim/run jobs | Same DB + provider keys per job type |
| Dashboard | `frontend/` | `npm run dev` | UI | `NEXT_PUBLIC_API_URL`, optional Supabase |
| CLI | **NOT FOUND** as first-class product CLI | — | Alembic/scripts only | — |
| Scheduler | **NOT FOUND** | — | — | — |

**Job types** (`worker.py`): `ingest_channel`, `fetch_transcript`, `fetch_comments`, `classify_comments`, `cluster_comments`, `analyze_content`, `fetch_thumbnail`, `analyze_thumbnail`. Opportunity recompute is **synchronous API**, not a worker job.

---

## 4. Database Architecture

### Models (from `backend/app/models/`)

#### Workspaces / auth
- **`workspaces` / `workspace_members`** — multi-tenant ownership (`models/workspace.py`; migrations 011–012)

#### Channels
- **`channels`** — per-workspace YouTube channel projection; unique `(workspace_id, youtube_channel_id)`; metadata, uploads playlist, stats, `archived_at`
- **`channel_snapshots`** — append-only stats + `ingestion_job_id`
- **`channel_market_cohorts`** — manual tags: `market_leader` \| `emerging_challenger` \| `control` (`market/constants.py`)

#### Videos
- **`videos`** — unique `(channel_id, youtube_video_id)`; metadata, stats, derived engagement/title fields, `availability`, `is_short`, `content_format`
- **`video_snapshots`** — append-only view/like/comment + job provenance

#### Metrics
- **`channel_baselines`**, **`video_performance_metrics`** — relative performance, buckets, age buckets, z-scores, calculation version (`models/metrics.py`)

#### Jobs / costs / raw
- **`ingestion_jobs`** — queue status, progress JSON, attempts
- **`api_raw_responses`** — immutable JSONB payloads + processing version
- **`api_usage`** — YouTube quota ledger
- **`provider_runs`** — Apify/other provider cost/runtime

#### Transcripts
- **`transcripts`**, **`transcript_segments`** — status, quality score/status, raw payload, timestamped segments

#### Comments / demand
- **`comments`**, **`comment_collections`**
- **`comment_classifications`** — multi-label, extracts, prompt version, raw
- **`comment_embeddings`** — JSONB vectors (1024-d Voyage)
- **`comment_clusters`**, **`comment_cluster_members`** — demand scores

#### Content analysis
- **`content_analysis_runs`**, **`content_analysis_chunks`**
- **`content_structure_summaries`**, **`content_structure_sections`**

#### Thumbnails
- **`thumbnail_assets`** — BYTEA image, hash, version, CDN provenance
- **`thumbnail_analyses`** — vision JSON fields, cost/tokens

#### Opportunities
- **`opportunity_candidates`** — scores, gap_kinds, families, components_json; unique `(workspace_id, canonical_key)`
- **`opportunity_evidence`**
- **`opportunity_score_history`** — append-only
- **`opportunity_watchlist`**

#### Market “unified records”
- **No dedicated market video table.** Phase 6 builds **in-memory dict rows** in `market/join.py`.

### pgvector
- Extension enabled; **not used as column type** for similarity search. Clustering uses in-Python cosine on JSONB arrays.

### Alembic migrations

| File | Theme |
|------|--------|
| `001_phase1.py` | Core + `CREATE EXTENSION vector` |
| `002_phase2.py` | Transcripts |
| `003_transcript_keywords.py` | Keywords |
| `004_comments.py` | Comments |
| `005_comment_classifications.py` | Classify |
| `006_comment_demand.py` | Demand/embeddings |
| `007_content_analysis.py` | Content analysis |
| `008_content_structure.py` | Structure |
| `009_thumbnail_assets.py` | Thumbnail bytes |
| `010_thumbnail_analyses.py` | Vision analyses |
| `011_workspaces.py` | Multi-tenant |
| `012_workspace_user_id_len.py` | Auth field length |
| `013_private_video_isolation.py` | Workspace isolation |
| `014_channel_market_cohorts.py` | Market cohorts |
| `015_opportunity_candidates.py` | Opportunities |
| `016_opportunity_fit_scores.py` | Fit scores |
| `017_opp_families_watch.py` | Families + watchlist |

---

## 5. Phase 1 Audit — Factual YouTube Data

### Implemented capabilities
Manual channel add (`UC…` or `@handle`), resolve via `channels.list`, uploads playlist pagination, batched `videos.list`, upsert + snapshots, raw API storage, quota ledger, resume via job progress, longform-relative performance metrics (median baselines, buckets, age buckets).

### Main files
`ingestion/pipeline.py`, `ingestion/persist.py`, `services/youtube/{client,resolver,resolve,normalize,quota}.py`, `metrics/*`, `api/routes/channels.py`, models `channel.py` / `video.py` / `metrics.py` / `job.py`

### Database
channels, channel_snapshots, videos, video_snapshots, baselines, performance metrics, jobs, api_raw_responses, api_usage

### External services
YouTube Data API v3: `channels.list`, `playlistItems.list`, `videos.list` (also defines unused `search.list`)

### Inputs → Processing → Outputs
User posts channel handle/ID → resolve → enumerate playlist → fetch video details → persist current + snapshots + metrics → optional transcript enqueue if `APIFY_AUTO_FETCH_AFTER_INGEST`

### Metrics
`relative_performance`, percentile/z/robust_z, `performance_bucket`, `age_bucket*`, `subscriber_ratio`, engagement proxies (`metrics/outliers.py`, `engagement.py`)

### UI
Competitors `/`, channel detail `/channels/[id]`, video detail `/videos/[id]`

### Tests
Integration ingest/resume/persist/purge; unit resolver/normalize/client/metrics

### Known limitations
No full YouTube URL parsing; no auto channel discovery; disappearing videos not tombstoned on re-ingest; `search.list` unused

### Status: **MOSTLY COMPLETE**

---

## 6. Phase 2 Audit — Transcript Intelligence

### Implemented
`TranscriptProvider` protocol + **only** `ApifyTranscriptProvider`; per-video `fetch_transcript` jobs; raw + normalized + segments; quality formula; ProviderRun costs; coverage APIs; dedup by quality status

### Quality formula (`transcripts/quality.py`)
Weights: coverage 0.40, timestamps 0.20, word_count 0.15, duplicates 0.10, language 0.10, integrity 0.05 → score 0–100. Bands: ≥85 excellent, ≥70 good, ≥55 usable, ≥30 poor else failed. Overrides for low coverage / tiny word count.

### Status: **COMPLETE**

---

## 7. Phase 3 Audit — Comment / Audience Intelligence

### Implemented
CommentThreads + replies fetch with policies; classify via Claude (`topic_request`, `question`, `missing_info`, `correction`, `disagreement`, `insider_claim`, `none`); Voyage embeddings; cosine clustering (≥0.82); channel demand board

### Comment Demand Score (`comments/demand.py`)
Raw: `log1p(authors)*4 + log1p(videos)*5 + log1p(likes)*2`, then min–max to 0–100 within family. Author collapse applied.

### Limitations
`is_eligible()` not applied in classify selection; fetch→classify→cluster are **manual separate buttons** (not auto-chained)

### Status: **MOSTLY COMPLETE**

---

## 8. Phase 4 Audit — Content Reverse Engineering

### Implemented
Chunk cache; Claude structure extract (roles, hook devices, archetypes); breakout/normal/under cohorts; deterministic title formulas + archetype alignment

### Taxonomies (`content/structure.py`, `title_formulas.py`)
- Roles: hook, context, body, conflict, reveal, close, other
- Hook devices: contradiction, question, pattern_interrupt, financial_stakes, personal_story, countdown, bold_claim, pov_scenario
- Archetypes: ladder, hidden_mechanics, myth_bust, pov_regret, case_breakdown, playbook, warning, origin_story
- Title formulas: every_level, pov_i, how_to, number_list, exposed_warning, vs_contrast, currency_stakes, question, other

### NOT FOUND
Research density / Research Depth Score; entity extraction; explicit curiosity-gap score taxonomy

### Status: **MOSTLY COMPLETE**

---

## 9. Phase 5 Audit — Thumbnail Intelligence

### Implemented
CDN acquire → Postgres BYTEA + hash/version; Anthropic vision JSON extract; inspect API; visual cohorts overlapping title tokens (Jaccard)

### Provider
**Anthropic vision only** (`comments/claude.py` `complete_json_with_image`); models via `ANTHROPIC_THUMBNAIL_MODEL` / fallback. No Tesseract/Google Vision.

### OCR
**PARTIAL** — LLM `visible_text` + word-count density, not pixel OCR

### Status: **COMPLETE** (within design scope)

---

## 10. Phase 6 Audit — Cross-Channel / Market Intelligence

### Implemented
- Unified **virtual** rows (`market/join.py`)
- Manual cohort tags (`ChannelMarketCohort`)
- Overview + outlier radar
- Pattern boards: frameworks, titles, thumb_archetypes, title_thumb_rel + generality classifier
- Cross-channel demand themes (merge clusters cosine/Jaccard)
- Component map: demand vs supply/performance/momentum/saturation (`map_board.py`)

### Production / animation / AI-usage fields
**NOT FOUND** in models or join. No allowed AI-usage statuses; no “visual appearance ≠ proof of AI” classifier (nothing to avoid).

### Leader/challenger
**PARTIAL** — manual only; no auto classification

### Status: **MOSTLY COMPLETE**

---

## 11. Phase 7 Audit — Gap + Opportunity Engine

### Overall: **MOSTLY COMPLETE** for 7A–7C as shipped; large design-spec score checklist **NOT FOUND**

### How opportunities are CREATED (actual pipeline)

```
Tracked channels’ comments → CommentClusters (Ph3)
        ↓
build_demand_themes()  (Ph6)  ──top 40──┐
build_pattern_board(frameworks) ─top 20─┼→ build_candidates()  (opportunity/generate.py)
build_map_board() bands ────────────────┘
        ↓
canonical_key = sha256("{kind}|{ref}")[:40]
score_bundle() + fit heuristics
assign_families() (title Jaccard ≥0.55)
        ↓
recompute_opportunities() upsert + evidence replace + score history
        ↓
GET /api/opportunities (+ weight_profile re-rank)
        ↓
frontend Opportunities page
```

**There is no `GapCandidate` table.** Gaps are `gap_kinds[]` on `OpportunityCandidate`.

**Gap kinds actually set:** `audience_gap`, `missing_info_gap`, `comment_demand_gap`, `angle_gap`, `format_gap`.

### Score inventory

| Score | Status | Formula location |
|-------|--------|------------------|
| DemandScore | COMPLETE | piecewise vol/ch + family boost — `scoring.py` |
| PerformanceScore | COMPLETE | 0.55 rel + 0.45 breakout + channel penalty |
| SupplyScore | COMPLETE | supply_n_90d tiers or band |
| SaturationRisk | COMPLETE | band Rising=80 Flat=40 |
| MomentumScore | COMPLETE | High/Med/Low bands |
| EmergingSignalScore | PARTIAL | `min(100, 20+3*n)` workspace-wide emerging outliers — **same on all candidates** |
| AudienceGapScore | MOSTLY COMPLETE | `0.65*demand + 0.35*(100-supply)` |
| ResearchGapScore | NOT FOUND | |
| NoveltyScore | COMPLETE | `(1 - max Jaccard vs 90d titles)*100` — `fit.py` |
| UnderexploitedDemandScore | NOT FOUND | |
| Framework fit | COMPLETE | pattern/theme heuristics — `fit.py` |
| Packaging fit | COMPLETE | workspace mean from title + title↔thumb boards (not per-candidate videos) |
| Separate title/thumb fit | NOT FOUND | |
| EvergreenScore | COMPLETE (thin) | `70 - 12*newsy_tokens`; momentum penalty |
| TimelinessScore | COMPLETE (thin) | `0.7*momentum + 0.3*saturation` |
| ProductionDifficulty / AIProductionFit / CharacterStoryFit | NOT FOUND | |
| ChannelFit / Familiarity / Stakes / Contradiction / HumanConsequence / CuriosityGap | NOT FOUND | |
| OpportunityScore | COMPLETE | weighted positive mean − `0.35 *` weighted (supply,saturation); profiles in `constants.py` |
| Confidence | MOSTLY COMPLETE | 0.35 ch + 0.30 evidence + 0.20 generality + 0.15 completeness |
| Evidence cards | PARTIAL | theme/cluster/pattern refs; **not video IDs** |
| Families | COMPLETE | title Jaccard; franchise NOT FOUND |
| White-space map API | PARTIAL | `GET /api/opportunities/map` exists; **UI unused** |
| Leaderboard / watchlist / score history | COMPLETE | |
| Alerts / persona / diversity / portfolio / ResearchPriority | NOT FOUND | |
| LLM angle generation | NOT FOUND | `angle_text` = theme title |

**Weight profiles:** `balanced`, `whitespace`, `growth` — `backend/app/opportunity/constants.py` (`opportunity_score_v1b`).

**Exact composite** (`scoring.py`):

```text
base = Σ(w_k * component_k) / Σ(w_k)   for positive keys present
sub  = Σ(w_k * component_k) / Σ(w_k)   for {supply, saturation} present
result = clamp(base - 0.35 * sub)
```

**UI:** `/opportunities` — recompute, filters (profile, confidence, gap, watched, family members), detail with components/evidence/history. No dedicated white-space map UI.

---

## 12. Current Opportunity Discovery Sources

| SOURCE | IMPLEMENTED? | HOW IT ENTERS SYSTEM | FILES | NOTES |
|--------|--------------|----------------------|-------|-------|
| Manually tracked competitor channels | YES | `POST /api/channels` | `channels.py`, `ingestion/` | Sole primary universe |
| All videos from tracked competitors | YES (upstream) | ingest → market join | `ingestion/`, `market/join.py` | Feeds patterns/map, not direct candidates |
| Comments | YES | fetch → classify → cluster → themes | `comments/`, `market/demand_themes.py` | Primary demand candidates |
| Transcripts | PARTIAL | content structure → framework patterns | `content/`, `market/patterns.py` | Format candidates only |
| Topics (normalized topic tree) | NO | — | — | Token overlap heuristics only |
| Audience requests / missing info | YES | classification families → themes | `comments/classify.py` | |
| Research gaps | NO | — | — | |
| Emerging channels (auto) | NO | manual cohort tag only | `market/cohorts.py` | Affects EmergingSignalScore if tagged |
| YouTube search / auto channels / auto external videos | NO | `search.list` unused | `services/youtube/client.py` | |
| Google/search trends | NO | — | — | |
| Live news / company news | NO | newsy **token heuristic only** | `opportunity/fit.py` | Docs-only as discovery |
| SEC / earnings / gov data | NO | — | — | |
| Reddit / forums / other social | NO | — | — | |
| Evergreen topic generation | NO | evergreen **score** only | `fit.py` | |
| External search / web / RSS / news APIs | NO | — | — | |

**Docs-only / deferred:** GapCandidate entity, research_gap kinds, LLM explain/angles, production-fit scores — appear in design specs under `docs/superpowers/`, not as generators in code.

---

## 13. Current Competitor Universe

| Question | Answer |
|----------|--------|
| How many channels stored? | **NOT VERIFIED** from live DB. Repo fixtures reference MagnatesMedia-style sample IDs only. Soft cap default `WORKSPACE_MAX_CHANNELS=10`. |
| Manually entered? | **YES** — only path |
| Auto competitor discovery? | **NO** |
| Auto emerging/small channels? | **NO** (manual `emerging_challenger` tag) |
| Videos outside tracked channels? | **NO** |
| Channel/video relevance scores? | **NOT FOUND** |
| Cohort labels? | **YES** — manual leader/challenger/control |
| Cohorts affect Phase 7? | **PARTIALLY** — emerging outlier count → shared EmergingSignalScore; prefer_emerging on market outliers UI |

---

## 14. Live Information Capability

**Answer: NO**

The system cannot discover “Company announces $70B AI investment today” unless a **tracked YouTube competitor already covered it** (and that coverage entered via ingest/comments/themes). No news/RSS/SEC/earnings/trends/web ingestion exists. Evergreen “newsy” tokens only **down-weight** titles in `evergreen_score`.

---

## 15. Evergreen Discovery Capability

**Cannot independently generate** evergreen topics (credit-card payment rails, restaurant economics, etc.) without a tracked competitor discussing them (via titles/comments/frameworks already in the workspace).

What exists: thin **EvergreenScore** heuristic on candidate titles already produced from demand themes/patterns — not an evergreen discovery engine.

---

## 16. Background Jobs & Scheduling

| JOB | FREQUENCY | INPUT | OUTPUT | FILE |
|-----|-----------|-------|--------|------|
| Worker poll loop | every `WORKER_POLL_SECONDS` (default 1s) | queued `ingestion_jobs` | job run + DB writes | `jobs/worker.py` |
| ingest_channel | on-demand enqueue | channel id/handle | channels/videos/metrics | `ingestion/pipeline.py` |
| fetch_transcript | on-demand | video ids | transcripts | `transcripts/pipeline.py` |
| fetch_comments | on-demand | video targets | comments | `comments/pipeline.py` |
| classify_comments | on-demand | comments | classifications | `classify_pipeline.py` |
| cluster_comments | on-demand | classifications | clusters | `demand_pipeline.py` |
| analyze_content | on-demand | transcripts | structure | `content/pipeline.py` |
| fetch/analyze_thumbnail | on-demand | videos | assets/analyses | `thumbnails/pipeline.py` |
| opportunities recompute | on-demand HTTP POST | market signals | opportunity_* tables | `opportunity/persist.py` |
| Celery beat / cron / GHA | **NOT FOUND** | — | — | — |

---

## 17. Provider / Integration Architecture

| INTERFACE | IMPLEMENTATIONS | FILES | REUSABILITY |
|-----------|-----------------|-------|-------------|
| `TranscriptProvider` | Apify only | `transcripts/provider.py`, `apify.py` | High — add providers |
| `ClaudeCompleter` / vision | `ClaudeClient` | `comments/claude.py` | High for Phase 8 LLM |
| `VoyageEmbedder` | `VoyageClient` | `comments/voyage.py` | High for semantic discovery |
| `YouTubeClient` | Data API v3 | `services/youtube/client.py` | High; search unused |
| StorageProvider | **NOT FOUND** | BYTEA in `thumbnail.py` | Need for media Phase 8 |
| SearchProvider / NewsProvider | **NOT FOUND** | — | Must add for broader discovery |
| Job abstraction | `IngestionJob` + worker dispatch | `models/job.py`, `worker.py` | High |

---

## 18. AI / LLM Architecture

- **Providers:** Anthropic (classify, structure, thumbnails); Voyage (embeddings); OpenAI unused
- **Models:** env `ANTHROPIC_MODEL` (default haiku), optional framework/thumbnail overrides; `VOYAGE_EMBEDDING_MODEL=voyage-4`
- **Structured outputs:** JSON parse + closed menus
- **Prompt versions:** `classify_v1`, `framework_extractor_v1`, `thumbnail_extractor_v1`, spine_v1 — stored on rows
- **Retries:** YouTube tenacity; Apify retries config; LLM **NOT VERIFIED** as sophisticated retry layer beyond client
- **Cost/tokens:** ProviderRun + analysis run fields; classify cost estimate
- **Phase 7:** **no LLM** — deterministic scoring
- **Caching:** thumbnail analysis cache by `(image_hash, prompt_version, model)`
- **No `backend/ai/` directory**

---

## 19. Dashboard / UI

| Route | Purpose | Backend |
|-------|---------|---------|
| `/` Competitors | Add/list/delete channels, quota | channels, quota |
| `/channels/[id]` | Overview, videos, refresh ingest | channels |
| `/videos/[id]` | Detail + transcript fetch | videos |
| `/transcripts` | Coverage, fetch, viewer | channels transcript APIs |
| `/audience` | Collect / Insights / Demand | comments APIs |
| `/frameworks` | Analyze, Structure, Cohorts, Titles | frameworks APIs |
| `/thumbnails` | Acquire, Inspect, Cohorts | thumbnails APIs |
| `/market` | Overview, Outliers, Patterns, Demand, Map | market APIs |
| `/opportunities` | Leaderboard, detail, watch, recompute | opportunities APIs |
| `/login` | Supabase auth | — |

Phase 7: leaderboard + detail strong; white-space map **API-only** (`opportunitiesMap` in `api.ts` unused by page).

---

## 20. API Architecture

Routers under `/api` from `main.py`:

- **Channels/jobs/quota/videos/transcripts:** `api/routes/channels.py`
- **Comments/demand:** `comments.py`
- **Content/frameworks:** `frameworks.py`
- **Thumbnails:** `thumbnails.py`
- **Market:** `market.py` — overview, videos, outliers, cohorts PUT, patterns, demand, map
- **Opportunities:** `opportunities.py` — list, map, detail, watch, recompute

---

## 21. Actual End-to-End Data Flow

```
Manual channel add (UC / @handle)
  → YouTube channels.list / playlistItems.list / videos.list
  → channels + videos + snapshots + api_raw_responses + api_usage
  → recalculate_channel_metrics (performance buckets)
  → [optional] enqueue fetch_transcript (Apify)
  → [manual] fetch_comments → classify (Claude) → cluster (Voyage)
  → [manual] analyze_content (Claude structure) + title formulas
  → [manual] fetch_thumbnail + analyze_thumbnail (Claude vision)
  → Market join (in-memory) + patterns + demand themes + map bands
  → POST /api/opportunities/recompute
  → OpportunityCandidate (+ evidence, history, families)
  → Opportunities dashboard
```

Workers handle ingest/transcript/comment/content/thumbnail jobs only. Market + opportunities are **request-time compute** (persist on recompute).

---

## 22. Testing & Reliability

- **~242** backend tests across **~65** files; frontend **4** tests
- Categories: ingest, transcripts, comments, content, thumbnails, auth/caps, worker, market, opportunity scoring/fit/families/API
- **Gaps:** no full generate.py end-to-end from rich market fixtures; white-space UI untested; frontend largely untested; live provider E2E **NOT VERIFIED** as routine

---

## 23. Security / Configuration

- Secrets via env (see `.env.example`); `config.py`: “Secrets never have defaults”
- Expected vars: `YOUTUBE_API_KEY`, `APIFY_*`, `ANTHROPIC_*`, `VOYAGE_*`, `DATABASE_URL`, `SUPABASE_*`, `AUTH_DISABLED`, workspace caps, worker concurrency, quota knobs
- Local **`.env`** and **`frontend/.env.local`** exist and are gitignored — treat as secret stores
- Hardcoded API keys in tracked source: **NOT FOUND** (tests use placeholders)
- OAuth YouTube upload: **NOT FOUND** (API key read-only Data API)

---

## 24. Technical Debt / Risks

| Priority | Issue |
|----------|-------|
| CRITICAL | Discovery universe = tracked channels only; Phase 7 cannot see “today’s news” or evergreen outside that set |
| HIGH | Manual multi-stage pipelines (comment/content/thumb) — incomplete data → weak/empty opportunities |
| HIGH | EmergingSignalScore not per-candidate; packaging_fit workspace-global |
| HIGH | Positive weight keys sum to 0.94 not 1.0 (renormalized — comment in constants misleading) |
| MEDIUM | pgvector unused; JSONB embeddings limit scale |
| MEDIUM | Thumbnails in DB BYTEA — scalability |
| MEDIUM | In-process worker tied to API process — no separate scale-out |
| MEDIUM | Docs drift (`architecture.md`, README 7A “no fit scores”, evidence video-ID claim) |
| LOW | Classify eligibility helper unused; thumbnail UI bucket name mismatches |

---

## 25. Readiness for Broader Discovery

### Already exists
Workspace multi-tenancy; YouTube client (incl. unused search); job queue; embeddings + clustering; market join/map; OpportunityCandidate upsert/scoring/families/watch/history; evidence JSON shape; weight profiles; Voyage/Claude clients

### Must add
News/RSS/SEC/search/Reddit providers; candidate source kinds beyond demand_theme/pattern; relevance scoring; optional channel/video auto-ingest; schedulers for continuous poll; schema for external documents/events

### Phase 7 that can stay
`scoring.py` composite, confidence, weight profiles, persist upsert/history, families, watchlist API/UI — if new sources emit compatible component fields

### Where sources should enter
**Best hook:** produce rows that feed `build_candidates()` (or a sibling generator) → same `canonical_key` upsert path in `opportunity/persist.py`. Alternative earlier hook: invent `CommentCluster`-like or “external theme” objects that `build_demand_themes` / map can consume.

### Schema
Likely: `external_signals` / `discovery_candidates` tables; extend `primary_source_kind`; provenance fields; maybe native vector indexes

### Missing providers
Search, News/RSS, Filings, WebFetch, Storage (if storing docs)

### Reusable workers
`IngestionJob` + worker dispatch pattern + reclaim/caps — extend job types

### Risks
Scoring calibrated on YouTube-relative metrics will mis-rank non-YouTube sources; quota/cost explosion; provenance dilution; opportunity spam without diversity constraints

---

## 26. Readiness for Phase 8 Production

| Capability | Status | Paths |
|------------|--------|-------|
| 8A project + research job | **COMPLETE** | `production/`, `models/production.py`, `019_production_8a.py`, job `research_project` |
| Source library + claim ledger | **COMPLETE (8A)** | `production_sources`, `production_claims`; script_usable gate |
| Creative brief + story architecture | **COMPLETE (8A)** | project JSON columns; OpenAI `gpt-4.1` |
| Approve for Script | **COMPLETE (8A)** | `POST .../approve-script` |
| Deep web research | PARTIAL | DataForSEO news when configured; else thin-external flag |
| Script generation (8B) | NOT FOUND | |
| Fact checking beyond claim status | PARTIAL | claim statuses only |
| Originality checking | PARTIAL | novelty Jaccard + 8A competitor synthesis |
| Title generation | NOT FOUND | title **classification** exists |
| Title scoring | PARTIAL | formulas + alignment + packaging_fit |
| Thumbnail generation / image gen | NOT FOUND | analysis only `thumbnails/` |
| Voice/TTS (8C) | NOT FOUND | |
| Character consistency / storyboard / AI video | NOT FOUND | |
| Motion graphics / Remotion / FFmpeg (8D) | NOT FOUND | |
| Music / SFX / captions / auto edit / render | NOT FOUND | |
| QC | NOT FOUND | |
| YouTube upload / Analytics API (8E) | NOT FOUND | Data API read ingest only |

---

## 27. Reusable Infrastructure

Definitely reuse: FastAPI+auth+caps; SQLAlchemy session; Alembic; job worker + `IngestionJob`; YouTube client/quota; TranscriptProvider pattern; ClaudeClient; VoyageClient; ProviderRun/cost fields; prompt_version columns; market join patterns; opportunity scoring/persist/UI; snapshot/raw provenance pattern; pytest fixtures; workspace isolation.

---

## 28. Missing Capabilities

Broader discovery sources; GapCandidate hierarchy/topic tree; research/production/persona scores; live alerts; continuous schedulers; object storage; native pgvector usage; Phase 8 production stack; auto pipeline chaining; video-level opportunity evidence; white-space map UI; channel/video relevance.

---

## 29. Recommended Integration Points

1. **Broader discovery candidates** → new generator feeding `recompute_opportunities` / `OpportunityCandidate` with new `primary_source_kind` values
2. **External documents** → new tables + optional embeddings via Voyage → themes analogous to `build_demand_themes`
3. **YouTube expansion** → wire unused `search.list` + relevance filters into ingest enqueue
4. **Phase 8B+** → script/voice/render/upload on same worker; reuse `ProductionProject` + script_usable claims; OpenAI for text, not Claude
5. **Scheduling** → add external cron/Railway cron hitting enqueue/recompute endpoints (none exists today)

---

## 30. Final Implementation State Matrix

| CAPABILITY | STATUS | MAIN FILES | NOTES |
|------------|--------|------------|-------|
| Phase 1 YouTube facts | MOSTLY COMPLETE | `ingestion/`, `services/youtube/` | Manual channels only |
| Phase 2 transcripts | COMPLETE | `transcripts/` | Apify |
| Phase 3 comments/demand | MOSTLY COMPLETE | `comments/` | Manual stage chain |
| Phase 4 content RE | MOSTLY COMPLETE | `content/` | No research density/NER |
| Phase 5 thumbnails | COMPLETE | `thumbnails/` | Vision LLM OCR |
| Phase 6 market intel | MOSTLY COMPLETE | `market/` | Virtual join; manual cohorts |
| Phase 7 opportunities | MOSTLY COMPLETE | `opportunity/` | Themes+frameworks only |
| Live news discovery | NOT FOUND | — | |
| Evergreen idea generation | NOT FOUND | `fit.py` score only | |
| Auto competitor discovery | NOT FOUND | `search.list` unused | |
| Celery/cron scheduler | NOT FOUND | in-process worker | |
| pgvector similarity queries | STUBBED | ext on, JSONB used | |
| Phase 8A research/creative | **COMPLETE** | `production/`, `/production` UI | OpenAI gpt-4.1; Approve for Script |
| Phase 8B script/packaging | **COMPLETE** | `production/script.py`, `020_production_8b` | beats + titles + thumbs; Approve Script |
| Phase 8C–8E | NOT FOUND | — | voice/render/upload |
| Multi-tenant auth | COMPLETE | `auth/`, workspaces | |
| Opportunity leaderboard UI | COMPLETE | `opportunities/page.tsx` | |
| White-space map UI | STUBBED | API only | |
| Evidence video IDs | PARTIAL | generate evidence kinds | Doc disagrees |

---

### TOP 10 FACTS THE NEXT AI MUST KNOW BEFORE MODIFYING THIS SYSTEM

1. **Opportunity ideas are not invented** — they are minted from Phase 6 **demand themes** (top 40) and **multi-channel framework patterns** (top 20) over **manually tracked channels only** (`opportunity/generate.py`).
2. **No `GapCandidate` model** — only `OpportunityCandidate.gap_kinds` JSONB.
3. **Phase 7 scoring is deterministic (no LLM)**; LLM is used in classify/structure/thumbnails only.
4. **There is no continuous discovery scheduler** — everything is on-demand enqueue or `POST /opportunities/recompute`.
5. **The discovery universe cannot see today’s news** without a tracked YouTube competitor covering it first.
6. **Jobs live in Postgres and run inside the API process** (`jobs/worker.py`), not Celery.
7. **pgvector is installed but embeddings are JSONB** — do not assume SQL `vector` operators work out of the box.
8. **EmergingSignalScore is a workspace-wide constant**, not per-theme evidence of emerging coverage.
9. **Market “unified records” are not a table** — they are computed dicts in `market/join.py`.
10. **Trust code over docs** where they conflict: README 7A “no fit scores” is stale; opportunity evidence often lacks video IDs despite `docs/opportunity-scoring.md`; `docs/architecture.md` may lag README.
