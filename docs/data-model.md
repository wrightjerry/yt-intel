# Data model (Phase 1)

PostgreSQL, Supabase-compatible. UUID primary keys except where a YouTube ID is the natural key.

Provenance is a documentation contract, not a column on every field:

- **SOURCE FACT** — copied from YouTube JSON
- **DERIVED METRIC** — calculated in `app/metrics`
- Snapshots are facts at a point in time (source), not derived

## Tables

### channels

Current projection of a competitor channel.

| Column | Kind | Notes |
|---|---|---|
| id | — | UUID |
| youtube_channel_id | source | Canonical `UC…`, unique |
| title, description, custom_url, country | source | |
| thumbnail_url | source | Highest-res available |
| uploads_playlist_id | source | |
| subscriber_count | source | NULL if hidden |
| hidden_subscriber_count | source | bool |
| video_count, view_count | source | Channel-level stats |
| published_at | source | |
| stats_collected_at | source | When counts were fetched |
| last_ingested_at | derived clock | |
| archived_at | — | Soft remove from default lists |

### channel_snapshots

Append-only. `(youtube_channel_id, observed_at, ingestion_job_id)` uniqueness to prevent duplicate writes from the same job tick.

### videos

Current projection. Natural key `youtube_video_id`.

Source: title, description, published_at, duration_iso, duration_seconds (parsed — **derived from source duration string**), category_id, tags, default_language, default_audio_language, live_broadcast_content, privacy_status, embeddable, topic_categories, thumbnail_url, view_count, like_count, comment_count, stats_collected_at.

Derived (deterministic heuristics, not AI): `age_in_days`, `views_per_day`, `likes_per_1000_views`, `comments_per_1000_views`, `engagement_proxy`, title flags, `is_short`.

`like_count` / `comment_count` NULL means unavailable, not zero.

### video_snapshots

Append-only facts: view/like/comment counts + channel subscriber count at observation + source + job id.

### channel_baselines

One row per `(channel_id, reference_group, calculation_version)` latest replace. History of baseline runs can be added later; Phase 1 keeps current + version stamp.

`reference_group`: `all_longform`, `previous_10`, `previous_20`, `previous_30`.

### video_performance_metrics

One row per `(video_id, reference_group, calculation_version)`. Phase 1 writes `all_longform` and `previous_20`.

Includes relative_performance, percentile_rank, z_score, robust_z_score, performance_bucket, age_bucket, age_bucket_relative_performance.

### ingestion_jobs

Job graph. Parent `ingest_channel` may be the only type in Phase 1 (stages recorded in `progress` JSON). Status: pending, running, completed, failed, retrying, partially_completed.

### api_raw_responses

Insert-only JSONB `payload`, provider, endpoint, collected_at, processing_version, job_id, item_id (channel or video id).

### api_usage

One row per HTTP call: endpoint, quota_units, ok, status_code, occurred_at, job_id.

## Indexes

- videos(channel_id), videos(published_at)
- video_snapshots(video_id), video_snapshots(observed_at)
- video_performance_metrics(video_id)
- ingestion_jobs(status)
- channels(youtube_channel_id) unique
- videos(youtube_video_id) unique

### comment_embeddings (Phase 3C)

One Voyage vector per classified comment per demand family (`request`, `question`, `missing`, `pushback`). Unique `(comment_id, family)`. `embedding` is JSONB (1024 floats). Hash-skip when text+model unchanged.

### comment_clusters / comment_cluster_members (Phase 3C)

Channel-level cosine clusters. Derived, rebuilt on each demand job. Members point at comment IDs. Score is min-max 0–100 within family on the channel.

## Intentionally deferred

thumbnails, title_analysis (AI), frameworks, gaps, opportunities. Add in later Alembic revisions with FKs to `videos` / `channels`.
