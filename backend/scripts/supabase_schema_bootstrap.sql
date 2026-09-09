BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 001_phase1

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE ingestion_jobs (
    id VARCHAR(36) NOT NULL, 
    job_type VARCHAR(64) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    channel_id VARCHAR(36), 
    input_ref TEXT, 
    provider VARCHAR(32) DEFAULT 'youtube' NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    error TEXT, 
    attempts INTEGER DEFAULT '0' NOT NULL, 
    item_count INTEGER DEFAULT '0' NOT NULL, 
    skipped_count INTEGER DEFAULT '0' NOT NULL, 
    progress JSONB, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_ingestion_jobs_status ON ingestion_jobs (status);

CREATE TABLE channels (
    id VARCHAR(36) NOT NULL, 
    youtube_channel_id VARCHAR(32) NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT, 
    custom_url VARCHAR(255), 
    country VARCHAR(8), 
    thumbnail_url TEXT, 
    uploads_playlist_id VARCHAR(64), 
    subscriber_count BIGINT, 
    hidden_subscriber_count BOOLEAN DEFAULT false NOT NULL, 
    video_count INTEGER, 
    view_count BIGINT, 
    published_at TIMESTAMP WITH TIME ZONE, 
    stats_collected_at TIMESTAMP WITH TIME ZONE, 
    last_ingested_at TIMESTAMP WITH TIME ZONE, 
    archived_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (youtube_channel_id)
);

CREATE UNIQUE INDEX ix_channels_youtube_channel_id ON channels (youtube_channel_id);

ALTER TABLE ingestion_jobs ADD CONSTRAINT fk_ingestion_jobs_channel FOREIGN KEY(channel_id) REFERENCES channels (id);

CREATE TABLE channel_snapshots (
    id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    observed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    subscriber_count BIGINT, 
    view_count BIGINT, 
    video_count INTEGER, 
    source VARCHAR(32) DEFAULT 'youtube' NOT NULL, 
    ingestion_job_id VARCHAR(36), 
    PRIMARY KEY (id), 
    CONSTRAINT uq_channel_snap_job UNIQUE (channel_id, observed_at, ingestion_job_id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_channel_snapshots_channel_id ON channel_snapshots (channel_id);

CREATE INDEX ix_channel_snapshots_observed_at ON channel_snapshots (observed_at);

CREATE TABLE videos (
    id VARCHAR(36) NOT NULL, 
    youtube_video_id VARCHAR(16) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    title TEXT NOT NULL, 
    description TEXT, 
    published_at TIMESTAMP WITH TIME ZONE, 
    thumbnail_url TEXT, 
    duration_iso VARCHAR(32), 
    duration_seconds INTEGER, 
    is_short BOOLEAN DEFAULT false NOT NULL, 
    category_id VARCHAR(16), 
    tags JSONB, 
    default_language VARCHAR(16), 
    default_audio_language VARCHAR(16), 
    live_broadcast_content VARCHAR(32), 
    privacy_status VARCHAR(32), 
    embeddable BOOLEAN, 
    topic_categories JSONB, 
    view_count BIGINT, 
    like_count BIGINT, 
    comment_count BIGINT, 
    stats_collected_at TIMESTAMP WITH TIME ZONE, 
    age_in_days INTEGER, 
    views_per_day FLOAT, 
    likes_per_1000_views FLOAT, 
    comments_per_1000_views FLOAT, 
    engagement_proxy FLOAT, 
    title_length INTEGER, 
    title_word_count INTEGER, 
    title_contains_number BOOLEAN, 
    title_contains_currency BOOLEAN, 
    title_contains_question BOOLEAN, 
    title_contains_negative_language BOOLEAN, 
    title_contains_positive_language BOOLEAN, 
    availability VARCHAR(32) DEFAULT 'public' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_videos_channel_youtube UNIQUE (channel_id, youtube_video_id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id)
);

CREATE INDEX ix_videos_channel_id ON videos (channel_id);

CREATE INDEX ix_videos_published_at ON videos (published_at);

CREATE TABLE video_snapshots (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    observed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    view_count BIGINT, 
    like_count BIGINT, 
    comment_count BIGINT, 
    channel_subscriber_count_at_observation BIGINT, 
    source VARCHAR(32) DEFAULT 'youtube' NOT NULL, 
    ingestion_job_id VARCHAR(36), 
    PRIMARY KEY (id), 
    CONSTRAINT uq_video_snap_job UNIQUE (video_id, observed_at, ingestion_job_id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_video_snapshots_video_id ON video_snapshots (video_id);

CREATE INDEX ix_video_snapshots_observed_at ON video_snapshots (observed_at);

CREATE TABLE channel_baselines (
    id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    reference_group VARCHAR(32) NOT NULL, 
    video_count INTEGER NOT NULL, 
    median_views FLOAT, 
    mean_views FLOAT, 
    stddev_views FLOAT, 
    mad_views FLOAT, 
    calculation_version VARCHAR(32) NOT NULL, 
    calculated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_channel_baseline UNIQUE (channel_id, reference_group, calculation_version), 
    FOREIGN KEY(channel_id) REFERENCES channels (id)
);

CREATE INDEX ix_channel_baselines_channel_id ON channel_baselines (channel_id);

CREATE TABLE video_performance_metrics (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    reference_group VARCHAR(32) NOT NULL, 
    relative_performance FLOAT, 
    percentile_rank FLOAT, 
    z_score FLOAT, 
    robust_z_score FLOAT, 
    performance_bucket VARCHAR(32), 
    age_bucket VARCHAR(16), 
    age_bucket_relative_performance FLOAT, 
    subscriber_ratio FLOAT, 
    calculation_version VARCHAR(32) NOT NULL, 
    calculated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_video_perf UNIQUE (video_id, reference_group, calculation_version), 
    FOREIGN KEY(video_id) REFERENCES videos (id)
);

CREATE INDEX ix_video_performance_metrics_video_id ON video_performance_metrics (video_id);

CREATE TABLE api_raw_responses (
    id VARCHAR(36) NOT NULL, 
    provider VARCHAR(32) NOT NULL, 
    endpoint VARCHAR(128) NOT NULL, 
    item_id VARCHAR(64), 
    collected_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    processing_version VARCHAR(32) NOT NULL, 
    payload JSONB NOT NULL, 
    ingestion_job_id VARCHAR(36), 
    PRIMARY KEY (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_api_raw_responses_job_id ON api_raw_responses (ingestion_job_id);

CREATE TABLE api_usage (
    id VARCHAR(36) NOT NULL, 
    provider VARCHAR(32) NOT NULL, 
    endpoint VARCHAR(128) NOT NULL, 
    quota_units INTEGER NOT NULL, 
    ok BOOLEAN DEFAULT true NOT NULL, 
    status_code INTEGER, 
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    ingestion_job_id VARCHAR(36), 
    error TEXT, 
    PRIMARY KEY (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_api_usage_occurred_at ON api_usage (occurred_at);

INSERT INTO alembic_version (version_num) VALUES ('001_phase1') RETURNING alembic_version.version_num;

-- Running upgrade 001_phase1 -> 002_phase2

ALTER TABLE videos ADD COLUMN content_format VARCHAR(32) DEFAULT 'unknown' NOT NULL;

UPDATE videos SET content_format = CASE
            WHEN live_broadcast_content = 'live' THEN 'live'
            WHEN live_broadcast_content = 'upcoming' THEN 'premiere'
            WHEN is_short IS TRUE OR COALESCE(duration_seconds, 999) <= 60 THEN 'short'
            WHEN duration_seconds IS NULL THEN 'unknown'
            ELSE 'long_form'
        END;

CREATE TABLE transcripts (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    provider VARCHAR(32) DEFAULT 'apify' NOT NULL, 
    provider_actor_id VARCHAR(128), 
    language VARCHAR(16), 
    transcript_type VARCHAR(32), 
    is_auto_generated BOOLEAN, 
    status VARCHAR(32) NOT NULL, 
    full_text TEXT, 
    word_count INTEGER, 
    segment_count INTEGER, 
    retrieved_at TIMESTAMP WITH TIME ZONE, 
    quality_score FLOAT, 
    quality_status VARCHAR(32), 
    coverage_ratio FLOAT, 
    quality_details JSONB, 
    raw_payload JSONB, 
    parser_version VARCHAR(32), 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_transcripts_video_id UNIQUE (video_id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_transcripts_video_id ON transcripts (video_id);

CREATE INDEX ix_transcripts_quality_status ON transcripts (quality_status);

CREATE INDEX ix_transcripts_status ON transcripts (status);

CREATE TABLE transcript_segments (
    id VARCHAR(36) NOT NULL, 
    transcript_id VARCHAR(36) NOT NULL, 
    segment_index INTEGER NOT NULL, 
    start_seconds FLOAT NOT NULL, 
    end_seconds FLOAT NOT NULL, 
    duration_seconds FLOAT NOT NULL, 
    text TEXT NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_transcript_segment_index UNIQUE (transcript_id, segment_index), 
    FOREIGN KEY(transcript_id) REFERENCES transcripts (id)
);

CREATE INDEX ix_transcript_segments_transcript_id ON transcript_segments (transcript_id);

CREATE TABLE provider_runs (
    id VARCHAR(36) NOT NULL, 
    provider VARCHAR(32) NOT NULL, 
    actor_id VARCHAR(128), 
    videos_requested INTEGER DEFAULT '1' NOT NULL, 
    videos_successful INTEGER DEFAULT '0' NOT NULL, 
    videos_failed INTEGER DEFAULT '0' NOT NULL, 
    runtime_seconds FLOAT, 
    estimated_cost_usd FLOAT, 
    retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    provider_run_id VARCHAR(64), 
    ingestion_job_id VARCHAR(36), 
    extra JSONB, 
    PRIMARY KEY (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_provider_runs_job_id ON provider_runs (ingestion_job_id);

UPDATE alembic_version SET version_num='002_phase2' WHERE alembic_version.version_num = '001_phase1';

-- Running upgrade 002_phase2 -> 003_transcript_keywords

ALTER TABLE transcripts ADD COLUMN keywords JSONB;

ALTER TABLE transcripts ADD COLUMN categories JSONB;

UPDATE alembic_version SET version_num='003_transcript_keywords' WHERE alembic_version.version_num = '002_phase2';

-- Running upgrade 003_transcript_keywords -> 004_comments

CREATE TABLE comment_collections (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    policy VARCHAR(32), 
    orders JSONB, 
    top_level_count INTEGER DEFAULT '0' NOT NULL, 
    reply_count INTEGER DEFAULT '0' NOT NULL, 
    youtube_comment_count INTEGER, 
    last_error TEXT, 
    collected_at TIMESTAMP WITH TIME ZONE, 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_comment_collections_video_id UNIQUE (video_id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE TABLE comments (
    id VARCHAR(36) NOT NULL, 
    youtube_comment_id VARCHAR(128) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    parent_youtube_id VARCHAR(128), 
    author_display_name TEXT, 
    author_channel_id VARCHAR(128), 
    text_raw TEXT NOT NULL, 
    text_normalized TEXT, 
    like_count INTEGER DEFAULT '0' NOT NULL, 
    published_at TIMESTAMP WITH TIME ZONE, 
    updated_at_yt TIMESTAMP WITH TIME ZONE, 
    reply_count INTEGER DEFAULT '0' NOT NULL, 
    is_reply BOOLEAN DEFAULT false NOT NULL, 
    collected_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    source VARCHAR(64) DEFAULT 'youtube.data_api.v3' NOT NULL, 
    raw_payload JSONB, 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_comments_video_youtube UNIQUE (video_id, youtube_comment_id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_comments_video_id ON comments (video_id);

CREATE INDEX ix_comments_parent_youtube_id ON comments (parent_youtube_id);

UPDATE alembic_version SET version_num='004_comments' WHERE alembic_version.version_num = '003_transcript_keywords';

-- Running upgrade 004_comments -> 005_comment_classifications

CREATE TABLE comment_classifications (
    id VARCHAR(36) NOT NULL, 
    comment_id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    labels JSONB NOT NULL, 
    topic TEXT, 
    question TEXT, 
    missing_info TEXT, 
    content_hash VARCHAR(64) NOT NULL, 
    prompt_version VARCHAR(32) NOT NULL, 
    model VARCHAR(128) NOT NULL, 
    classified_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    raw_payload JSONB, 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_comment_classifications_comment_id UNIQUE (comment_id), 
    FOREIGN KEY(comment_id) REFERENCES comments (id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_comment_classifications_video_id ON comment_classifications (video_id);

UPDATE alembic_version SET version_num='005_comment_classifications' WHERE alembic_version.version_num = '004_comments';

-- Running upgrade 005_comment_classifications -> 006_comment_demand

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE comment_embeddings (
    id VARCHAR(36) NOT NULL, 
    comment_id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    family VARCHAR(32) NOT NULL, 
    text TEXT NOT NULL, 
    content_hash VARCHAR(64) NOT NULL, 
    model VARCHAR(128) NOT NULL, 
    embedding JSONB NOT NULL, 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_comment_embeddings_comment_family UNIQUE (comment_id, family), 
    FOREIGN KEY(comment_id) REFERENCES comments (id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_comment_embeddings_channel_family ON comment_embeddings (channel_id, family);

CREATE TABLE comment_clusters (
    id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    family VARCHAR(32) NOT NULL, 
    title TEXT NOT NULL, 
    comment_count INTEGER DEFAULT '0' NOT NULL, 
    video_count INTEGER DEFAULT '0' NOT NULL, 
    like_sum INTEGER DEFAULT '0' NOT NULL, 
    score FLOAT DEFAULT '0' NOT NULL, 
    version VARCHAR(32) NOT NULL, 
    built_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_comment_clusters_channel_family ON comment_clusters (channel_id, family);

CREATE TABLE comment_cluster_members (
    id VARCHAR(36) NOT NULL, 
    cluster_id VARCHAR(36) NOT NULL, 
    comment_id VARCHAR(36) NOT NULL, 
    embedding_id VARCHAR(36) NOT NULL, 
    text TEXT NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_comment_cluster_members UNIQUE (cluster_id, comment_id), 
    FOREIGN KEY(cluster_id) REFERENCES comment_clusters (id), 
    FOREIGN KEY(comment_id) REFERENCES comments (id), 
    FOREIGN KEY(embedding_id) REFERENCES comment_embeddings (id)
);

CREATE INDEX ix_comment_cluster_members_comment_id ON comment_cluster_members (comment_id);

UPDATE alembic_version SET version_num='006_comment_demand' WHERE alembic_version.version_num = '005_comment_classifications';

-- Running upgrade 006_comment_demand -> 007_content_analysis

CREATE TABLE content_analysis_runs (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    transcript_id VARCHAR(36), 
    status VARCHAR(32) NOT NULL, 
    analysis_version VARCHAR(32) NOT NULL, 
    prompt_version VARCHAR(64) NOT NULL, 
    model VARCHAR(128) DEFAULT '' NOT NULL, 
    source_hash VARCHAR(64) NOT NULL, 
    word_count INTEGER, 
    duration_seconds INTEGER, 
    chunk_count INTEGER DEFAULT '0' NOT NULL, 
    input_tokens INTEGER, 
    output_tokens INTEGER, 
    cost_usd FLOAT, 
    error TEXT, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    ingestion_job_id VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_content_analysis_runs_video_version UNIQUE (video_id, analysis_version), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id), 
    FOREIGN KEY(transcript_id) REFERENCES transcripts (id), 
    FOREIGN KEY(ingestion_job_id) REFERENCES ingestion_jobs (id)
);

CREATE INDEX ix_content_analysis_runs_channel_id ON content_analysis_runs (channel_id);

CREATE INDEX ix_content_analysis_runs_status ON content_analysis_runs (status);

CREATE TABLE content_analysis_chunks (
    id VARCHAR(36) NOT NULL, 
    run_id VARCHAR(36) NOT NULL, 
    chunk_index INTEGER NOT NULL, 
    start_seconds FLOAT NOT NULL, 
    end_seconds FLOAT NOT NULL, 
    text_hash VARCHAR(64) NOT NULL, 
    token_estimate INTEGER DEFAULT '0' NOT NULL, 
    text TEXT NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_content_analysis_chunks_run_index UNIQUE (run_id, chunk_index), 
    FOREIGN KEY(run_id) REFERENCES content_analysis_runs (id)
);

CREATE INDEX ix_content_analysis_chunks_run_id ON content_analysis_chunks (run_id);

UPDATE alembic_version SET version_num='007_content_analysis' WHERE alembic_version.version_num = '006_comment_demand';

-- Running upgrade 007_content_analysis -> 008_content_structure

CREATE TABLE content_structure_summaries (
    id VARCHAR(36) NOT NULL, 
    run_id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    archetype VARCHAR(64) NOT NULL, 
    archetype_rationale TEXT DEFAULT '' NOT NULL, 
    prompt_version VARCHAR(64) NOT NULL, 
    model VARCHAR(128) NOT NULL, 
    first_stake_start FLOAT, 
    first_stake_end FLOAT, 
    conflict_peak_start FLOAT, 
    conflict_peak_end FLOAT, 
    reveal_start FLOAT, 
    reveal_end FLOAT, 
    raw_json TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_content_structure_summaries_run UNIQUE (run_id), 
    FOREIGN KEY(run_id) REFERENCES content_analysis_runs (id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id)
);

CREATE INDEX ix_content_structure_summaries_channel_id ON content_structure_summaries (channel_id);

CREATE INDEX ix_content_structure_summaries_video_id ON content_structure_summaries (video_id);

CREATE TABLE content_structure_sections (
    id VARCHAR(36) NOT NULL, 
    run_id VARCHAR(36) NOT NULL, 
    section_index INTEGER NOT NULL, 
    role VARCHAR(32) NOT NULL, 
    start_seconds FLOAT NOT NULL, 
    end_seconds FLOAT NOT NULL, 
    pct_duration FLOAT, 
    function_text TEXT DEFAULT '' NOT NULL, 
    devices_json TEXT DEFAULT '[]' NOT NULL, 
    evidence_quote TEXT DEFAULT '' NOT NULL, 
    evidence_start FLOAT, 
    evidence_end FLOAT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now(), 
    PRIMARY KEY (id), 
    CONSTRAINT uq_content_structure_sections_run_index UNIQUE (run_id, section_index), 
    FOREIGN KEY(run_id) REFERENCES content_analysis_runs (id)
);

CREATE INDEX ix_content_structure_sections_run_id ON content_structure_sections (run_id);

UPDATE alembic_version SET version_num='008_content_structure' WHERE alembic_version.version_num = '007_content_analysis';

-- Running upgrade 008_content_structure -> 009_thumbnail_assets

CREATE TABLE thumbnail_assets (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    source_url TEXT NOT NULL, 
    image_bytes BYTEA NOT NULL, 
    width INTEGER NOT NULL, 
    height INTEGER NOT NULL, 
    file_format VARCHAR(32) NOT NULL, 
    file_size INTEGER NOT NULL, 
    image_hash VARCHAR(64) NOT NULL, 
    retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    source VARCHAR(64) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    error TEXT, 
    is_current BOOLEAN DEFAULT false NOT NULL, 
    version INTEGER DEFAULT '1' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id)
);

CREATE INDEX ix_thumbnail_assets_channel_id ON thumbnail_assets (channel_id);

CREATE INDEX ix_thumbnail_assets_video_id ON thumbnail_assets (video_id);

CREATE INDEX ix_thumbnail_assets_image_hash ON thumbnail_assets (image_hash);

CREATE UNIQUE INDEX uq_thumbnail_assets_video_current ON thumbnail_assets (video_id) WHERE is_current IS TRUE;

UPDATE alembic_version SET version_num='009_thumbnail_assets' WHERE alembic_version.version_num = '008_content_structure';

-- Running upgrade 009_thumbnail_assets -> 010_thumbnail_analyses

CREATE TABLE thumbnail_analyses (
    id VARCHAR(36) NOT NULL, 
    video_id VARCHAR(36) NOT NULL, 
    channel_id VARCHAR(36) NOT NULL, 
    asset_id VARCHAR(36) NOT NULL, 
    image_hash VARCHAR(64) NOT NULL, 
    analysis_version VARCHAR(64) NOT NULL, 
    prompt_version VARCHAR(64) NOT NULL, 
    model VARCHAR(128) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    input_tokens INTEGER DEFAULT '0' NOT NULL, 
    output_tokens INTEGER DEFAULT '0' NOT NULL, 
    cost_usd FLOAT, 
    visible_text TEXT DEFAULT '' NOT NULL, 
    text_word_count INTEGER DEFAULT '0' NOT NULL, 
    text_char_count INTEGER DEFAULT '0' NOT NULL, 
    text_density VARCHAR(32) DEFAULT 'none' NOT NULL, 
    numbers_present BOOLEAN DEFAULT false NOT NULL, 
    currency_present BOOLEAN DEFAULT false NOT NULL, 
    percent_present BOOLEAN DEFAULT false NOT NULL, 
    face_present BOOLEAN DEFAULT false NOT NULL, 
    face_count INTEGER DEFAULT '0' NOT NULL, 
    logo_present BOOLEAN DEFAULT false NOT NULL, 
    brand_count INTEGER DEFAULT '0' NOT NULL, 
    primary_brands_json TEXT DEFAULT '[]' NOT NULL, 
    primary_subject VARCHAR(64) NOT NULL, 
    secondary_subjects_json TEXT DEFAULT '[]' NOT NULL, 
    layout VARCHAR(64) NOT NULL, 
    split_screen BOOLEAN DEFAULT false NOT NULL, 
    visual_conflict VARCHAR(64) NOT NULL, 
    primary_emotion VARCHAR(64) NOT NULL, 
    secondary_emotions_json TEXT DEFAULT '[]' NOT NULL, 
    primary_archetype VARCHAR(64) NOT NULL, 
    secondary_archetype VARCHAR(64), 
    title_thumb_relationship VARCHAR(64) NOT NULL, 
    confidence FLOAT DEFAULT '0' NOT NULL, 
    evidence_notes TEXT DEFAULT '' NOT NULL, 
    raw_json TEXT, 
    error TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(video_id) REFERENCES videos (id), 
    FOREIGN KEY(channel_id) REFERENCES channels (id), 
    FOREIGN KEY(asset_id) REFERENCES thumbnail_assets (id)
);

CREATE INDEX ix_thumbnail_analyses_channel_id ON thumbnail_analyses (channel_id);

CREATE INDEX ix_thumbnail_analyses_video_id ON thumbnail_analyses (video_id);

CREATE INDEX ix_thumbnail_analyses_asset_id ON thumbnail_analyses (asset_id);

CREATE INDEX ix_thumbnail_analyses_cache ON thumbnail_analyses (image_hash, prompt_version, model);

UPDATE alembic_version SET version_num='010_thumbnail_analyses' WHERE alembic_version.version_num = '009_thumbnail_assets';

-- Running upgrade 010_thumbnail_analyses -> 011_workspaces

CREATE TABLE workspaces (
    id VARCHAR(36) NOT NULL, 
    name TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE workspace_members (
    id VARCHAR(36) NOT NULL, 
    workspace_id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(64) NOT NULL, 
    role VARCHAR(32) DEFAULT 'owner' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_workspace_user UNIQUE (workspace_id, user_id), 
    FOREIGN KEY(workspace_id) REFERENCES workspaces (id)
);

CREATE INDEX ix_workspace_members_workspace_id ON workspace_members (workspace_id);

CREATE INDEX ix_workspace_members_user_id ON workspace_members (user_id);

INSERT INTO workspaces (id, name) VALUES ('00000000-0000-0000-0000-000000000001', 'Legacy');

ALTER TABLE channels ADD COLUMN workspace_id VARCHAR(36);

ALTER TABLE ingestion_jobs ADD COLUMN workspace_id VARCHAR(36);

ALTER TABLE api_usage ADD COLUMN workspace_id VARCHAR(36);

UPDATE channels SET workspace_id = '00000000-0000-0000-0000-000000000001';

UPDATE ingestion_jobs SET workspace_id = '00000000-0000-0000-0000-000000000001';

UPDATE api_usage SET workspace_id = '00000000-0000-0000-0000-000000000001';

ALTER TABLE channels ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE ingestion_jobs ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE channels ADD CONSTRAINT fk_channels_workspace FOREIGN KEY(workspace_id) REFERENCES workspaces (id);

ALTER TABLE ingestion_jobs ADD CONSTRAINT fk_ingestion_jobs_workspace FOREIGN KEY(workspace_id) REFERENCES workspaces (id);

ALTER TABLE api_usage ADD CONSTRAINT fk_api_usage_workspace FOREIGN KEY(workspace_id) REFERENCES workspaces (id);

CREATE INDEX ix_channels_workspace_id ON channels (workspace_id);

CREATE INDEX ix_ingestion_jobs_workspace_id ON ingestion_jobs (workspace_id);

CREATE INDEX ix_api_usage_workspace_id ON api_usage (workspace_id);

ALTER TABLE channels DROP CONSTRAINT channels_youtube_channel_id_key;

DROP INDEX ix_channels_youtube_channel_id;

CREATE INDEX ix_channels_youtube_channel_id ON channels (youtube_channel_id);

ALTER TABLE channels ADD CONSTRAINT uq_channels_workspace_youtube UNIQUE (workspace_id, youtube_channel_id);

UPDATE alembic_version SET version_num='011_workspaces' WHERE alembic_version.version_num = '010_thumbnail_analyses';

-- Running upgrade 011_workspaces -> 012_workspace_user_id_len

ALTER TABLE workspace_members ALTER COLUMN user_id TYPE VARCHAR(64);

UPDATE alembic_version SET version_num='012_workspace_user_id_len' WHERE alembic_version.version_num = '011_workspaces';

COMMIT;

