# yt-intel

YouTube competitive intelligence engine for reverse-engineering what makes channels and videos work—from public data only.

Ingest competitors, score channel-relative performance, mine transcripts and comments for demand, extract content/title/thumbnail patterns, then surface research-backed opportunities. This is **not** a generic analytics dashboard. It does not claim CTR, retention, RPM, or impressions. Those are not public.

> APIs determine facts. Statistics determine anomalies. AI determines patterns. Humans determine strategy.

## Where the product is

| Slice | Status | What you can do |
|---|---|---|
| **Phase 1 — Facts** | Done | Add a channel, enumerate uploads, snapshots, channel-relative performance. **Competitors** nav. |
| **Phase 2 — Transcripts** | Done | Apify fetch, quality, timestamped viewer. **Transcripts** nav. |
| **Phase 3A — Comment ingest** | Done | YouTube Data API threads + replies, coverage, Collect tab. |
| **Phase 3B — Classify** | Done | Claude Haiku labels stored comments (7 labels). **Audience → Insights**. |
| **Phase 3C — Demand** | Done | Voyage `voyage-4` embeddings, channel-level clusters, demand scores. **Audience → Demand**. Still not “make this video.” |
| **Phase 4A — Content spine** | Done | Frameworks Analyze tab: eligible transcripts → chunk cache + analysis runs. |
| **Phase 4B — Structure** | Done | LLM extract sections/hooks/archetype; Structure tab. |
| **Phase 4C — Cohorts** | Done | Breakout/Normal/Under structure board + Compare. |
| **Phase 4D — Titles** | Done | Deterministic title formulas + alignment board on Frameworks → Titles. |
| **Phase 5A — Thumbnail acquire** | Done | Thumbnails Acquire tab: download originals into Postgres BYTEA, hash/version, CDN fallback. |
| **Phase 5B — Thumbnail inspect** | Done | Vision extract (`analyze_thumbnail`) + Inspect 3-pane; Analyze selected / Analyze 15. |
| **Phase 5C — Thumbnail cohorts** | Done | Deterministic Breakout/Normal/Under visual board + evidence images. |
| **Phase 6A — Market spine** | Done | Workspace Market nav: Overview counts + Outlier Radar + channel cohort tags. No LLM. |
| **Phase 6B — Pattern boards** | Done | Market → Patterns: frameworks / titles / thumbs / title↔thumb aggregates + evidence. |
| **Phase 6C — Demand + Map** | Done | Cross-channel demand themes + component map (no opportunity scores). |
| **Phase 7A — Opportunity spine** | Done | Opportunities nav: recompute candidates from Market demand/patterns, scored leaderboard + evidence. No LLM / no fit scores. |
| **Phase 7B — Fit & packaging** | Done | Novelty / framework / packaging / evergreen / timeliness; profile re-rank without changing facts; differentiation notes. |
| **Phase 7C — Families & workflow** | Done | Near-duplicate families, watchlist, append-only score history on upsert recompute. LLM explain deferred. |

YouTube daily quota lives on **Competitors** (`/`). Fetch and Classify are separate buttons on Audience Collect.

Details: [docs/architecture.md](docs/architecture.md) · [docs/data-model.md](docs/data-model.md) · [docs/metrics.md](docs/metrics.md)

## Architecture

```
frontend (Next.js)  →  FastAPI  →  Postgres 16 + pgvector
                         │
                    job worker (in-process)
                         │
         YouTube Data API v3  ·  Apify transcripts  ·  Anthropic Haiku  ·  Voyage embeddings
                         │
              api_raw_responses (immutable JSON)
              channels / videos (current projection)
              *_snapshots (append-only)
              *_metrics (derived, versioned)
              comments + comment_classifications (labels, never rewrite text_raw)
```

## Setup

### 1. Environment

```bash
cp .env.example .env
```

Set at least:

- `YOUTUBE_API_KEY` — [Google Cloud Console](https://console.cloud.google.com/) → enable **YouTube Data API v3** → create an API key.
- `DATABASE_URL` — default matches docker-compose below.
- `AUTH_DISABLED=true` — local single-workspace mode (default for now). Closed beta: set `false` and configure Supabase (below).

For later slices:

- Phase 2: `APIFY_API_TOKEN`, `APIFY_TRANSCRIPT_ACTOR_ID`
- Phase 3B: `ANTHROPIC_API_KEY` (model default `claude-haiku-4-5`)
- Phase 3C: `VOYAGE_API_KEY` (model default `voyage-4`). OpenAI is unused.

#### Closed beta auth (Supabase)

1. Create a Supabase project (Postgres + Auth).
2. Disable public signup; create users in **Authentication → Users → Add user** with **email + password** (not magic link).
3. Copy the project URL, anon/publishable key, and JWT secret (Legacy HS256 and/or JWKS) into:
   - Backend: `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `AUTH_DISABLED=false`
   - Frontend: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_AUTH_DISABLED=false`
4. Run migrations against the DB you will use (`alembic upgrade head`, or the SQL bootstrap if your network blocks Postgres ports).
5. Login page uses **email + password** (`signInWithPassword`). Each user gets a private workspace.

**Local tip:** If your laptop cannot connect to Supabase Postgres (connection timeouts), keep Auth on Supabase but point `DATABASE_URL` at local Docker for development. Deploy the API (Railway/Render) to talk to Supabase DB for real testers.

Soft caps (env): `WORKSPACE_MAX_CHANNELS`, `WORKSPACE_MAX_JOBS_PER_DAY`, `WORKSPACE_MAX_THUMBNAIL_ANALYZE_PER_DAY`.

### 2. Database

```bash
docker compose up -d db
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
```

Postgres is published on **5433** so it does not collide with a local 5432.

### 3. API

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

A background worker starts with the API and polls `ingestion_jobs`.

### 4. Frontend

```bash
cd frontend
npm install
echo 'NEXT_PUBLIC_API_URL=http://localhost:8000' > .env.local
npm run dev
```

Open http://localhost:3000

### YouTube API

Create a project, enable YouTube Data API v3, restrict the key if you can. Phase 1 uses:

| Endpoint | Typical cost |
|---|---|
| `channels.list` | 1 |
| `playlistItems.list` | 1 / 50 videos |
| `videos.list` | 1 / 50 videos |

A 400-video channel costs on the order of **20 units**.

### Apify / Anthropic / Voyage

- **Apify** — Phase 2 transcripts. Configurable Actor ID; do not hard-code it in app code.
- **Anthropic** — Phase 3B comment classification (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`).
- **Voyage** — Phase 3C embeddings (`VOYAGE_API_KEY`, `VOYAGE_EMBEDDING_MODEL=voyage-4`). Not used for classify. First 200M tokens/account are free.
- **OpenAI** — reserved in config, unused.

## How to add a channel

1. Open the dashboard.
2. Paste `@handle` or a `UC…` id (URLs are rejected).
3. Watch the job. When it completes, open the channel.
4. Relative performance is **views / channel long-form median**, labeled **derived**. Raw view counts are labeled **fact**.
5. Hidden likes or subscribers render as `unavailable`, never `0`.

## Migrations

```bash
cd backend
alembic upgrade head
alembic downgrade -1   # only if you intend to drop Phase 1 tables
```

## Tests

```bash
cd backend
pytest tests/unit -q
# integration (needs docker compose db):
pytest tests/integration -q
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `YOUTUBE_API_KEY is not set` | Empty `.env` |
| Job fails with quota exceeded | Daily 10k units used; wait or use another key. Do not hammer retries. |
| Channel not found | Use `@handle` (from the channel page) or the `UC…` id. URLs are not accepted. |
| Frontend cannot load | API not on :8000, or CORS. Default CORS is `http://localhost:3000`. |
| `connection refused` on db | `docker compose up -d db` and wait for healthcheck. Port is **5433**. |
| Shorts dominating the median | Default baseline excludes duration ≤ 60s. Filter “Long-form” on the videos table. |
| Deleted videos missing | Uploads playlist can list IDs that `videos.list` omits. Job is `partially_completed`. |
| Classify sits on `running` after a code save | `uvicorn --reload` killed the worker. New process reclaims the job when the old PID is dead (usually on the next poll, ~1s). Do not click Classify again while a row is `running` / `retrying`. |
| Collect classified count frozen mid-job | Classify commits labels at the end of the job. Refresh after `completed`. |
| Demand empty after classify | Click **Build demand** on Audience → Demand. Needs `VOYAGE_API_KEY`. Hash-skip means a second run embeds 0. |
| Thumbnail Analyze fails immediately | Needs `ANTHROPIC_API_KEY`. Analyze uses stored Postgres bytes (no YouTube CDN). |

## Out of scope (still)

- Fabricate YouTube Analytics (CTR, retention, RPM, impressions)
- Rank by views/subscribers as the primary metric
- Overwrite snapshot history or rewrite `comments.text_raw`
- Treat `insider_claim` as verified employment
- Treat Opportunities as a publish mandate (research suggestions only)
- Optional LLM “explain” narration for opportunities (deferred)
