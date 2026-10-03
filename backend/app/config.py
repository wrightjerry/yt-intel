"""Application settings. Secrets never have defaults."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    youtube_api_key: str = ""
    apify_api_token: str = ""
    apify_transcript_actor_id: str = ""
    apify_transcript_timeout: int = 180
    apify_transcript_max_retries: int = 3
    apify_auto_fetch_after_ingest: bool = False
    apify_auto_fetch_max: int = 50
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1"
    # Phase 8 production LLM (falls back to openai_model if empty)
    openai_production_model: str = "gpt-4.1"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-4-5"
    anthropic_framework_model: str = ""
    anthropic_thumbnail_model: str = ""
    anthropic_critic_model: str = ""
    content_structure_prompt_version: str = "framework_extractor_v1"

    # Phase 8B long-form script duration (Victoria WPM × minutes)
    script_default_target_minutes: float = 15.0
    script_duration_min_minutes: float = 11.0
    script_duration_max_minutes: float = 20.0
    narrator_wpm: float = 145.0
    # Optional spoken-voice notes injected into script prompts (not a Channel Bible)
    product_voice_notes: str = ""

    voyage_api_key: str = ""
    voyage_embedding_model: str = "voyage-4"

    # ElevenLabs (Phase 8C voice — optional until Generate Voice)
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_multilingual_v2"
    production_storage_dir: str = "storage/production"

    # DataForSEO (discovery V1 — optional; app starts without these)
    dataforseo_login: str = ""
    dataforseo_password: str = ""

    database_url: str = "postgresql+psycopg://ytintel:ytintel@localhost:5433/ytintel"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"

    youtube_daily_quota: int = 10_000
    # Per-workspace share of the shared Google project key (UI + hard enqueue guard).
    workspace_youtube_daily_quota: int = 2_000
    # Stop new YouTube work when project remaining falls below this (shared-key safety net).
    youtube_project_reserve: int = 500
    youtube_max_playlist_pages: int = 500
    youtube_timeout_connect: float = 10.0
    youtube_timeout_read: float = 30.0
    youtube_max_retries: int = 5

    shorts_max_seconds: int = 60
    min_bucket_n: int = 5
    previous_n_min: int = 3
    calculation_version: str = "perf_v1"
    ingest_processing_version: str = "ingest_v1"

    bucket_severe: float = 0.5
    bucket_under: float = 0.8
    bucket_normal: float = 1.25
    bucket_strong: float = 2.0
    bucket_major: float = 4.0

    worker_poll_seconds: float = 1.0
    # Parallel in-process claim loops (one job per loop at a time).
    worker_concurrency: int = 4
    # Soft cap: prefer not to claim more running jobs for a workspace than this.
    workspace_max_running_jobs: int = 4
    stale_running_seconds: int = 120
    stale_transcript_seconds: int = 600
    stale_comment_seconds: int = 300
    stale_classify_seconds: int = 3600
    stale_cluster_seconds: int = 3600
    stale_analyze_seconds: int = 3600
    stale_thumbnail_fetch_seconds: int = 3600
    stale_thumbnail_analyze_seconds: int = 3600
    transcript_parser_version: str = "transcript_v1"
    content_analysis_version: str = "content_v1"

    # Auth (Supabase JWT). AUTH_DISABLED=true for local single-workspace dev only.
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    auth_disabled: bool = False
    dev_workspace_id: str = "00000000-0000-0000-0000-000000000001"

    workspace_max_channels: int = 10
    workspace_max_jobs_per_day: int = 50  # override with WORKSPACE_MAX_JOBS_PER_DAY (local: 10000)
    workspace_max_thumbnail_analyze_per_day: int = 30  # override with WORKSPACE_MAX_THUMBNAIL_ANALYZE_PER_DAY

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def production_llm_model(self) -> str:
        """OpenAI model for Phase 8 production pipelines."""
        return (self.openai_production_model or self.openai_model or "gpt-4.1").strip()

    @property
    def critic_llm_model(self) -> str:
        """Anthropic model for Phase 8B independent script critic."""
        return (self.anthropic_critic_model or self.anthropic_model or "claude-haiku-4-5").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
