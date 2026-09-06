# Architecture

YouTube Competitive Intelligence Engine (`yt-intel`).

**Principle:** APIs determine facts. Statistics determine anomalies. AI determines patterns. Humans determine strategy.

This document started as the Phase 1 (Factual Data Engine) design. **Implemented now:** Phase 1 facts, Phase 2 transcripts, Phase 3A comment ingest, Phase 3B Haiku classification, Phase 3C Voyage demand clusters. **Not built:** Phase 4+ frameworks / thumbnails / opportunity engine.

Phase 1 sections below are still the factual-layer contract. Later slices reuse the same job table, raw JSON store, and provenance rules.

## 1. Spec review — ambiguities, risks, decisions

### Decisions made (inferred; no product-owner input required)

| Topic | Decision |
|---|---|
| Project name / path | `yt-intel` at `PROJECTS/AI PROJECTS/yt-intel` |
| Layout | Monorepo: FastAPI backend + Next.js frontend. Analysis never imported by the UI. |
| Job runner (Phase 1) | Postgres-backed `ingestion_jobs` + in-process async worker. No Redis/Celery until volume requires it. |
| Local database | Docker Compose Postgres 16 with `pgvector` image (extension enabled). Demand embeddings are JSONB float lists (Voyage-4, 1024-d). `DATABASE_URL` is Supabase-compatible. |
| YouTube client | `httpx`, not the Google discovery client. |
| Default outlier reference | All **long-form** public uploads on that channel (duration ≥ 61s). Shorts are ingested and flagged, excluded from the default baseline. |
| Secondary reference | Previous 20 long-form videos by `published_at`. Stored alongside the default so the UI can switch. |
| Shorts heuristic | `duration_seconds <= 60` → `is_short`. YouTube has no public `isShort` field. This is a **derived** flag, not a source fact. |
| Age-0 videos | `views_per_day = view_count / max(age_in_days, 1)` so same-day videos are not discarded. |
| Latest stats on `videos` | Convenience cache of the newest snapshot. History lives only in `video_snapshots` (append-only). |
| Custom `/c/` URLs | **Rejected.** Add channel accepts only `@handle` or `UC…`. No `search.list`. |
| Hidden likes / subscribers | Stored as SQL `NULL`, never coerced to 0. |
| Phase 1 tables first | Later slices add tables via Alembic (`transcripts`, `comments`, `comment_classifications`, `comment_embeddings`, `comment_clusters`). |

### Risks

- **Quota.** Default 10,000 units/day. Phase 1 enumeration is cheap (see §10). Comment/transcript phases are not.
- **Hidden stats.** `hiddenSubscriberCount` and disabled likes are real. Metrics skip NULL denominators; they never invent zeros.
- **Deleted / private videos.** Uploads playlist can contain IDs that `videos.list` omits. Those IDs are recorded as skipped, not as zero-view videos.
- **Playlist pagination.** Large channels (1k–5k videos) need many `playlistItems` pages. Jobs must checkpoint page tokens.
- **`/c/` and vanity URLs.** Ambiguous; search is a last resort and is logged as a 100-unit call.
- **Age comparison without history.** Until snapshots accumulate, age-bucket medians are same-channel, same-bucket, current-stats only. Day-N curves wait for Phase 1 refresh jobs over time.

### Out of Phase 1 (some of this is now built)

Phase 1 itself still does not fetch transcripts, comments, or call an LLM. Those are later slices on the same stack: Phase 2 transcripts, Phase 3A/3B comments + classification, Phase 3C demand clusters. Still out of the product: thumbnails, gap engine, opportunity scoring. No fake AI columns on fact rows; labels live on `comment_classifications`; clusters are derived.

## 2. Architecture

```
Browser (Next.js)
    │  REST JSON
    ▼
FastAPI
    │  enqueue
    ▼
ingestion_jobs (Postgres)
    │  worker claims row
    ▼
YouTube Data API v3  ──► api_raw_responses (immutable JSON)
Apify transcripts            api_usage (quota ledger)
Anthropic Haiku (classify)   comment_classifications (AI labels)
Voyage voyage-4 (embed)      comment_embeddings / comment_clusters (derived)
    ▼
Normalizer → channels / videos (current projection)
           → channel_snapshots / video_snapshots (append-only)
           → comments (source text; never rewritten)
    ▼
Metrics engine (pure functions) → channel_baselines
                                 → video_performance_metrics
```

Layers:

1. **Providers** — YouTube HTTP client. Knows endpoints, retries, quota cost. Returns raw JSON.
2. **Normalizers** — Map raw JSON → typed Pydantic records. No metrics.
3. **Persistence** — Writes raw + normalized + snapshots. Never calls YouTube.
4. **Metrics** — Pure functions over normalized facts. Versioned.
5. **API** — Reads projections. Triggers jobs. Never calls YouTube directly from request handlers except health/quota checks.
6. **UI** — Renders facts vs derived metrics with provenance badges.

## 3. Database (Phase 1)

See [data-model.md](./data-model.md).

## 4. Repository layout

```
yt-intel/
  README.md
  docker-compose.yml
  .env.example
  docs/
  backend/                 # Python 3.12+ / FastAPI
    app/
      api/                 # HTTP only
      ingestion/          # job orchestration
      metrics/            # pure stats
      models/             # SQLAlchemy
      services/youtube/   # HTTP + resolve + normalize
      jobs/               # worker
    alembic/
    tests/
  frontend/                # Next.js App Router
```

## 5. Phase 1 scope

**In**

- Add channel by URL, handle, or channel ID
- Resolve canonical `UC…` ID
- Enumerate **uploads playlist** (not search)
- Ingest all public uploads available from that playlist
- Store metadata + current statistics
- Append snapshots
- Compute title heuristics, age, views/day, engagement proxies
- Channel baselines (median/mean/stddev/MAD)
- Relative performance, percentile, z-score, robust z-score
- Age-bucket relative performance
- Dashboard: competitors, channel overview, videos table
- Job status, errors, quota usage
- Tests for duration, metrics, resolver, mocked ingestion

**Out**

- Transcripts, comments, AI, thumbnails, embeddings, gaps, opportunities
- Auto competitor discovery
- Claiming CTR, retention, RPM, impressions

## 6. Phase 1 acceptance criteria

1. Paste `https://www.youtube.com/@…`, `@handle`, or `UCxxxx`.
2. Job reaches `completed` or `partially_completed` (never silent failure).
3. Every public uploads-playlist video with a `videos.list` hit is stored once.
4. UI shows title, published date, duration, views, likes, comments, age, relative performance, percentile, bucket.
5. Relative performance uses **that channel’s long-form median**, not subscriber ratio.
6. Re-ingest appends new snapshots; it does not overwrite old snapshot rows.
7. Hidden likes/subscribers render as “unavailable”, not 0.
8. Unit tests pass without live API keys.
9. Provenance: source fields vs derived metrics are labeled in the UI.

## 7. YouTube Data API v3 endpoints (Phase 1)

| Endpoint | Cost | Why |
|---|---|---|
| `channels.list` | 1 | Resolve by `id` or `forHandle`. Read `snippet`, `statistics`, `contentDetails` (uploads playlist id). |
| `playlistItems.list` | 1 / page | Enumerate `contentDetails.relatedPlaylists.uploads`. `maxResults=50`. `part=contentDetails,status`. Page token checkpointed on the job after every page. |
| `videos.list` | 1 / 50 IDs | `part=snippet,contentDetails,statistics,status,topicDetails`. |

Never used in Phase 1: `commentThreads`, `comments`, `captions`, `search.list`.

## 8. Ingestion flow

```
POST /api/channels
  → parse input
  → insert ingestion_job (ingest_channel, pending)
  → worker:

1. Resolve → canonical channel_id
2. channels.list → store raw + upsert channel + channel_snapshot
3. playlistItems.list loop (page token checkpointed on the job)
4. videos.list in batches of 50
5. For each video: upsert video (latest cache) + insert video_snapshot
6. Derive title/age/engagement fields (deterministic)
7. Calculate baselines + performance metrics (calculation_version)
8. Mark job completed / partially_completed
```

Phase 1 ingest still does not invoke AI or queue transcript/comment jobs. Those job types (`fetch_transcript`, `fetch_comments`, `classify_comments`) are handled by the same in-process worker. The worker stamps `progress.worker_pid` on claim; if `uvicorn --reload` kills the process, the next loop reclaims `running` jobs whose owner PID is dead.

## 9. Quota waste avoidance

- Uploads via playlist, never `search.list` for videos.
- `videos.list` batches of 50.
- `playlistItems` requests `contentDetails` only (IDs), not full snippets; snippets come from `videos.list`.
- Re-ingest of the same channel reuses the stored uploads playlist id; still re-lists because new uploads appear, but does not re-resolve handles unless the stored id is missing.
- Worker stops on `quotaExceeded` without retry-storming (see error handling).
- `api_usage` rows let the UI show remaining estimated daily units (default budget 10_000, configurable).
- No comment or caption calls in Phase 1.

Typical 400-video channel: 1 + ~8 playlist pages + 8 video batches ≈ **17 units**.

## 10. Error handling

- **httpx timeouts** (connect 10s, read 30s).
- **tenacity** retries: 429 / 500 / 503, exponential backoff, max 5 attempts, respect `Retry-After`.
- **403 quotaExceeded / dailyLimitExceeded:** do not retry; fail job with actionable error; remaining work stays pending for the next day.
- **404 / empty videos.list items:** skip; increment `skipped_count`; continue.
- **Partial batch failure:** job → `partially_completed` with `error` listing skipped IDs.
- **No infinite loops.** Max playlist pages configurable (default 500 pages = 25,000 videos).
- Structured logs: job id, endpoint, quota units, item counts. Secrets never logged.

## 11. Raw vs normalized coexistence

| Store | Mutability | Role |
|---|---|---|
| `api_raw_responses` | Insert-only | Exact provider payload + endpoint + timestamp + job id + processing_version |
| `channels`, `videos` | Upsert latest projection | Query-friendly current facts. `stats_collected_at` records when the cached counts were taken. |
| `*_snapshots` | Insert-only | Time series. Never updated. |
| `video_performance_metrics` | Replace-by-version | Derived. `calculation_version` + `reference_group` + `calculated_at`. |

The UI must not present a derived column as a YouTube metric.

## 12. Later phases

| Slice | Status |
|---|---|
| Phase 2 transcripts (Apify, quality, viewer) | Built |
| Phase 3A comment ingest (Data API, Collect tab) | Built |
| Phase 3B classify (Haiku, 7 labels, Insights) | Built |
| Phase 3C demand (Voyage `voyage-4`, JSONB embeddings, channel clusters, A-split Demand tab) | Built |
| Phase 4A content analysis spine (Frameworks Analyze, chunk runs, no LLM) | Built |
| Phase 4B structure extraction (LLM sections/hooks/archetype + Structure tab) | Built |
| Phase 4C–4D cohorts / titles | Not built |
| Phase 5 thumbnails | Not built |
| Phase 6–7 cross-channel / opportunity scoring | Not built |

**3B labels (do not expand in 3C):** `topic_request`, `question`, `missing_info`, `correction`, `disagreement`, `insider_claim`, `none`. Original comment text is never rewritten. `none` is a successful classification. `insider_claim` is a claim, not verification.

**3C providers:** Haiku stays on classify. Vectors are Voyage `voyage-4` (`VOYAGE_API_KEY`), stored as JSONB. Channel-level cosine clusters (threshold 0.82). Families: request / question / missing (scored) and pushback (correction + disagreement, listed, not mixed into demand score). `none` is not clustered. Insider stays on Insights. Do not use Claude as an embedder.

See `ai-analysis.md` and `opportunity-scoring.md` for the unused later-phase contracts.
