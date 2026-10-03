from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.services.youtube.resolver import parse_channel_input


class AddChannelRequest(BaseModel):
    input: str = Field(..., min_length=1, description="@handle or UC… channel ID")

    @field_validator("input")
    @classmethod
    def handle_or_uc_only(cls, value: str) -> str:
        parse_channel_input(value)
        return value.strip()


class ProvenanceField(BaseModel):
    kind: str
    label: str


class JobOut(BaseModel):
    id: str
    job_type: str
    status: str
    channel_id: str | None
    input_ref: str | None
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    attempts: int
    item_count: int
    skipped_count: int
    progress: dict | None

    model_config = {"from_attributes": True}


class ChannelListItem(BaseModel):
    id: str
    youtube_channel_id: str
    title: str
    thumbnail_url: str | None
    subscriber_count: int | None
    hidden_subscriber_count: bool
    video_count: int | None
    view_count: int | None
    last_ingested_at: datetime | None
    ingested_video_count: int
    latest_job_status: str | None

    model_config = {"from_attributes": True}


class ChannelOverview(BaseModel):
    id: str
    youtube_channel_id: str
    title: str
    description: str | None
    custom_url: str | None
    thumbnail_url: str | None
    subscriber_count: int | None
    hidden_subscriber_count: bool
    video_count: int | None
    view_count: int | None
    published_at: datetime | None
    stats_collected_at: datetime | None
    last_ingested_at: datetime | None
    ingested_video_count: int
    longform_count: int
    shorts_count: int
    median_views: float | None
    mean_views: float | None
    stddev_views: float | None
    mad_views: float | None
    upload_frequency_per_week: float | None
    reference_group: str
    calculation_version: str | None
    transcript_complete: int = 0
    transcript_excellent: int = 0
    transcript_good: int = 0
    transcript_usable: int = 0
    transcript_unavailable: int = 0
    transcript_poor: int = 0
    transcript_failed: int = 0
    transcript_pending: int = 0
    transcript_missing: int = 0
    transcript_coverage_pct: float = 0.0


class VideoRow(BaseModel):
    id: str
    youtube_video_id: str
    title: str
    thumbnail_url: str | None
    published_at: datetime | None
    duration_seconds: int | None
    is_short: bool
    view_count: int | None
    like_count: int | None
    comment_count: int | None
    age_in_days: int | None
    views_per_day: float | None
    likes_per_1000_views: float | None
    comments_per_1000_views: float | None
    relative_performance: float | None
    percentile_rank: float | None
    performance_bucket: str | None
    age_bucket: str | None
    age_bucket_relative_performance: float | None
    robust_z_score: float | None
    subscriber_ratio: float | None
    title_contains_question: bool | None
    title_contains_currency: bool | None
    content_format: str | None = None
    transcript_status: str | None = None
    transcript_quality: str | None = None
    transcript_coverage: float | None = None
    transcript_bucket: str | None = None
    transcript_job_status: str | None = None
    transcript_word_count: int | None = None
    transcript_quality_score: float | None = None


class VideoListResponse(BaseModel):
    items: list[VideoRow]
    total: int
    reference_group: str


class QuotaSummary(BaseModel):
    used_units: int
    daily_budget: int
    remaining_estimate: int
    project_used_units: int = 0
    project_daily_budget: int = 10_000
    project_remaining_estimate: int = 10_000
    block_reason: str | None = None


class TranscriptCoverage(BaseModel):
    video_count: int
    longform_count: int
    complete: int
    excellent: int = 0
    good: int = 0
    usable: int = 0
    unavailable: int
    poor: int
    failed: int
    pending: int
    missing: int = 0
    pending_jobs: int
    coverage_pct: float


class TranscriptChannelSummary(BaseModel):
    id: str
    youtube_channel_id: str
    title: str
    thumbnail_url: str | None
    longform_count: int
    complete: int
    excellent: int
    good: int
    usable: int
    unavailable: int
    poor: int
    failed: int
    pending: int
    missing: int
    pending_jobs: int
    coverage_pct: float
    estimated_cost_usd: float = 0.0


class TranscriptJobOut(JobOut):
    video_title: str | None = None
    youtube_video_id: str | None = None
    quality_status: str | None = None
    channel_title: str | None = None


class ProviderRunOut(BaseModel):
    id: str
    provider: str
    actor_id: str | None
    videos_requested: int
    videos_successful: int
    videos_failed: int
    runtime_seconds: float | None
    estimated_cost_usd: float | None
    retrieved_at: datetime
    provider_run_id: str | None

    model_config = {"from_attributes": True}


class TranscriptUsage(BaseModel):
    run_count: int
    videos_requested: int
    videos_successful: int
    videos_failed: int
    estimated_cost_usd: float
    last_retrieved_at: datetime | None
    runs: list[ProviderRunOut]


class TranscriptFetchRequest(BaseModel):
    mode: str = Field(default="missing", description="missing | failed | selected | outliers")
    video_ids: list[str] | None = None
    force: bool = False
    limit: int | None = Field(default=None, ge=1, le=50)
    pick: str = Field(default="latest", description="latest | oldest | relevance")


class TranscriptSegmentOut(BaseModel):
    segment_index: int
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    text: str


class TranscriptOut(BaseModel):
    id: str
    video_id: str
    provider: str
    provider_actor_id: str | None
    language: str | None
    transcript_type: str | None
    is_auto_generated: bool | None
    status: str
    full_text: str | None
    word_count: int | None
    segment_count: int | None
    retrieved_at: datetime | None
    quality_score: float | None
    quality_status: str | None
    coverage_ratio: float | None
    quality_details: dict | None
    parser_version: str | None
    keywords: list[str] | None = None
    categories: list[str] | None = None
    segments: list[TranscriptSegmentOut]


class VideoDetail(BaseModel):
    id: str
    youtube_video_id: str
    channel_id: str
    title: str
    description: str | None
    thumbnail_url: str | None
    published_at: datetime | None
    duration_seconds: int | None
    is_short: bool
    content_format: str
    view_count: int | None
    like_count: int | None
    comment_count: int | None
    default_language: str | None
    default_audio_language: str | None
    transcript: TranscriptOut | None


class CommentCoverage(BaseModel):
    longform_count: int
    collected: int
    comments_disabled: int
    failed: int
    pending: int
    missing: int
    comment_count: int
    coverage_pct: float


class CommentChannelSummary(BaseModel):
    id: str
    youtube_channel_id: str
    title: str
    thumbnail_url: str | None
    longform_count: int
    collected: int
    comments_disabled: int
    failed: int
    pending: int
    missing: int
    comment_count: int
    coverage_pct: float


class CommentFetchRequest(BaseModel):
    target: str = Field(default="missing", description="missing | all | outliers | top_10 | bottom_20 | selected | date_range")
    policy: str = Field(default="all", description="top_100 | top_250 | top_500 | all")
    video_ids: list[str] | None = None
    published_after: datetime | None = None
    published_before: datetime | None = None
    force: bool = False
    limit: int | None = Field(default=30, ge=1, le=30)


class CommentRefreshCountsRequest(BaseModel):
    video_ids: list[str] | None = None


class CommentClassifyRequest(BaseModel):
    video_ids: list[str]
    force: bool = False


class CommentVideoRow(BaseModel):
    id: str
    youtube_video_id: str
    title: str
    published_at: datetime | None
    comment_count: int | None
    stats_collected_at: datetime | None
    collected_top_level: int
    collected_replies: int
    status: str
    relative_performance: float | None
    classified_count: int = 0
    classify_pending: int = 0


class CommentOut(BaseModel):
    id: str
    youtube_comment_id: str
    parent_youtube_id: str | None
    author_display_name: str | None
    text_raw: str
    like_count: int
    published_at: datetime | None
    is_reply: bool
    reply_count: int
    labels: list[str] = []
    topic: str | None = None
    question: str | None = None
    missing_info: str | None = None
    classify_state: str = "not_sent"
    skip_reason: str | None = None


class CommentClassifySummary(BaseModel):
    stored: int
    classified: int
    labeled: int
    none: int
    not_sent: int
    skip_reasons: dict[str, int] = {}
    labels: dict[str, int] = {}
    input_tokens: int | None = None
    output_tokens: int | None = None
    prompt_version: str | None = None
    model: str | None = None


class CommentListOut(BaseModel):
    comments: list[CommentOut]
    summary: CommentClassifySummary


class DemandBuildRequest(BaseModel):
    pass


class DemandClusterRow(BaseModel):
    id: str
    family: str
    title: str
    comment_count: int
    video_count: int
    like_sum: int
    score: float


class DemandClusterCommentOut(CommentOut):
    video_id: str
    video_title: str | None = None


class DemandClusterDetail(BaseModel):
    cluster: DemandClusterRow
    wordings: list[str]
    comments: list[DemandClusterCommentOut]


class DemandBoardOut(BaseModel):
    families: dict[str, int]
    clusters: list[DemandClusterRow]
    built_at: datetime | None = None
    model: str | None = None
    version: str | None = None


class FrameworkCoverage(BaseModel):
    eligible: int
    analyzed: int
    chunks_ready: int = 0
    missing: int
    pending: int
    failed: int
    total_cost_usd: float = 0.0
    analysis_version: str
    prompt_version: str | None = None


class FrameworkVideoRow(BaseModel):
    id: str
    youtube_video_id: str
    title: str
    published_at: datetime | None
    duration_seconds: int | None
    relative_performance: float | None
    performance_bucket: str | None
    transcript_quality: str | None
    analysis_status: str
    chunk_count: int = 0
    cost_usd: float | None = None
    last_run_at: datetime | None = None
    analyzed: bool = False
    archetype: str | None = None


class FrameworkAnalyzeRequest(BaseModel):
    mode: str = Field(default="selected", description="selected | cohort15")
    stage: str = Field(default="structure", description="chunks | structure")
    video_ids: list[str] | None = None
    force: bool = False


class FrameworkStructureSectionOut(BaseModel):
    section_index: int
    role: str
    start_seconds: float
    end_seconds: float
    pct_duration: float | None = None
    function_text: str = ""
    devices: list[str] = Field(default_factory=list)
    evidence_quote: str = ""
    evidence_start: float | None = None
    evidence_end: float | None = None


class FrameworkStructureTiming(BaseModel):
    first_stake_start: float | None = None
    first_stake_end: float | None = None
    conflict_peak_start: float | None = None
    conflict_peak_end: float | None = None
    reveal_start: float | None = None
    reveal_end: float | None = None


class FrameworkStructureSummaryOut(BaseModel):
    archetype: str
    archetype_rationale: str
    model: str
    prompt_version: str
    cost_usd: float | None = None
    timing: FrameworkStructureTiming


class FrameworkStructureVideoMeta(BaseModel):
    id: str
    title: str
    published_at: datetime | None
    duration_seconds: int | None
    view_count: int | None = None
    relative_performance: float | None = None
    performance_bucket: str | None = None


class FrameworkStructureDetail(BaseModel):
    video: FrameworkStructureVideoMeta
    status: str
    summary: FrameworkStructureSummaryOut | None = None
    sections: list[FrameworkStructureSectionOut] = Field(default_factory=list)


class FrameworkStructureListRow(BaseModel):
    id: str
    title: str
    relative_performance: float | None = None
    performance_bucket: str | None = None
    structure_status: str
    archetype: str | None = None


class FrameworkCohortVideoRow(BaseModel):
    id: str
    title: str
    relative_performance: float | None = None
    performance_bucket: str | None = None
    hook_seconds: float | None = None
    archetype: str
    hook_devices: list[str] = Field(default_factory=list)
    first_stake_start: float | None = None


class FrameworkCohortColumn(BaseModel):
    n: int
    median_hook_seconds: float | None = None
    top_archetype: str | None = None
    top_archetype_share: float | None = None
    top_hook_device: str | None = None
    top_hook_device_share: float | None = None
    median_first_stake_start: float | None = None
    videos: list[FrameworkCohortVideoRow] = Field(default_factory=list)


class FrameworkCohortsOut(BaseModel):
    channel_id: str
    prompt_version: str
    cohorts: dict[str, FrameworkCohortColumn]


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


class ThumbnailCoverage(BaseModel):
    eligible: int
    stored: int
    analyzed: int = 0
    missing: int
    failed: int
    unavailable: int
    pending: int


class ThumbnailVideoRow(BaseModel):
    id: str
    youtube_video_id: str
    title: str
    thumbnail_url: str | None
    published_at: datetime | None
    relative_performance: float | None
    performance_bucket: str | None
    asset_status: str
    asset_id: str | None = None
    width: int | None = None
    height: int | None = None
    image_hash: str | None = None
    version: int | None = None


class ThumbnailAcquireRequest(BaseModel):
    mode: str = Field(default="selected", description="selected | cohort15")
    video_ids: list[str] | None = None
    force: bool = False


class ThumbnailAnalyzeRequest(BaseModel):
    mode: str = Field(default="selected", description="selected | cohort15")
    video_ids: list[str] | None = None
    force: bool = False


class ThumbnailInspectListRow(BaseModel):
    id: str
    youtube_video_id: str
    title: str
    published_at: datetime | None
    relative_performance: float | None
    performance_bucket: str | None
    analysis_status: str
    asset_id: str | None = None


class ThumbnailInspectDetail(BaseModel):
    video_id: str
    youtube_video_id: str
    title: str
    published_at: datetime | None
    relative_performance: float | None
    performance_bucket: str | None
    analysis_status: str
    asset_id: str | None = None
    width: int | None = None
    height: int | None = None
    image_hash: str | None = None
    version: int | None = None
    visible_text: str | None = None
    text_density: str | None = None
    text_word_count: int | None = None
    numbers_present: bool | None = None
    currency_present: bool | None = None
    percent_present: bool | None = None
    face_present: bool | None = None
    face_count: int | None = None
    logo_present: bool | None = None
    brand_count: int | None = None
    primary_brands: list[str] = []
    primary_subject: str | None = None
    secondary_subjects: list[str] = []
    layout: str | None = None
    split_screen: bool | None = None
    visual_conflict: str | None = None
    primary_emotion: str | None = None
    secondary_emotions: list[str] = []
    primary_archetype: str | None = None
    secondary_archetype: str | None = None
    title_thumb_relationship: str | None = None
    confidence: float | None = None
    evidence_notes: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class ThumbnailCohortVideoRow(BaseModel):
    id: str
    title: str
    relative_performance: float | None = None
    performance_bucket: str | None = None
    asset_id: str | None = None
    face_present: bool = False
    logo_present: bool = False
    numbers_present: bool = False
    currency_present: bool = False
    text_word_count: int = 0
    text_density: str | None = None
    primary_archetype: str | None = None
    layout: str | None = None
    primary_emotion: str | None = None
    visual_conflict: str | None = None
    title_thumb_relationship: str | None = None
    overlap_score: float = 0.0
    visible_text: str | None = None


class ThumbnailCohortColumn(BaseModel):
    n: int
    face_rate: float | None = None
    logo_rate: float | None = None
    number_rate: float | None = None
    currency_rate: float | None = None
    median_text_words: float | None = None
    top_text_density: str | None = None
    top_text_density_share: float | None = None
    top_archetype: str | None = None
    top_archetype_share: float | None = None
    top_layout: str | None = None
    top_layout_share: float | None = None
    top_emotion: str | None = None
    top_emotion_share: float | None = None
    conflict_rate: float | None = None
    top_title_rel: str | None = None
    top_title_rel_share: float | None = None
    median_overlap: float | None = None
    videos: list[ThumbnailCohortVideoRow] = Field(default_factory=list)


class ThumbnailCohortsOut(BaseModel):
    channel_id: str
    prompt_version: str
    model: str
    cohorts: dict[str, ThumbnailCohortColumn]


# --- Phase 6A Market ---


class MarketOverviewOut(BaseModel):
    channels_total: int
    channels_with_structure: int
    channels_with_thumb_analysis: int
    longform_videos: int
    longform_with_perf: int
    recent_90d: int
    recent_breakouts: int
    taxonomy_version: str
    calculation_version: str


class MarketVideoRow(BaseModel):
    workspace_id: str
    channel_id: str
    channel_title: str
    channel_cohort: str | None = None
    video_id: str
    youtube_video_id: str
    title: str
    published_at: datetime | None = None
    duration_seconds: int | None = None
    view_count: int | None = None
    views_per_day: float | None = None
    relative_performance: float | None = None
    percentile_rank: float | None = None
    performance_bucket: str | None = None
    age_bucket: str | None = None
    age_bucket_relative_performance: float | None = None
    subscriber_ratio: float | None = None
    content_archetype: str | None = None
    title_formula: str | None = None
    title_alignment: str | None = None
    thumb_archetype: str | None = None
    thumb_layout: str | None = None
    thumb_emotion: str | None = None
    title_thumb_relationship: str | None = None
    face_present: bool | None = None
    logo_present: bool | None = None
    numbers_present: bool | None = None
    text_density: str | None = None
    overlap_score: float | None = None
    has_transcript_good: bool = False
    is_structured: bool = False
    is_thumb_analyzed: bool = False
    has_comment_collection: bool = False
    taxonomy_version: str


class MarketVideosOut(BaseModel):
    items: list[MarketVideoRow]
    total: int
    taxonomy_version: str


class MarketChannelCohortRow(BaseModel):
    channel_id: str
    title: str
    cohort: str | None = None


class MarketChannelCohortsOut(BaseModel):
    items: list[MarketChannelCohortRow]
    taxonomy_version: str


class MarketCohortAssignment(BaseModel):
    channel_id: str
    cohort: str | None = None


class MarketCohortPutBody(BaseModel):
    assignments: list[MarketCohortAssignment]


# --- Phase 6B Patterns ---


class MarketPatternRobustness(BaseModel):
    channel_count: int
    n: int
    channels_positive: int


class MarketPatternRow(BaseModel):
    label: str
    n: int
    channel_count: int
    median_relative_performance: float | None = None
    breakout_rate: float | None = None
    underperformer_rate: float | None = None
    channels_positive: int | None = None
    generality: str | None = None
    high_concentration: bool = False
    robustness: MarketPatternRobustness | None = None
    insufficient_sample: bool = False


class MarketPatternBoardOut(BaseModel):
    board: str
    baseline: MarketPatternRow
    patterns: list[MarketPatternRow]
    taxonomy_version: str
    population_n: int


class MarketPatternEvidenceOut(BaseModel):
    board: str
    label: str
    total: int
    items: list[MarketVideoRow]
    taxonomy_version: str


# --- Phase 6C Demand + Map ---


class MarketDemandClusterOut(BaseModel):
    cluster_id: str
    channel_id: str
    channel_title: str
    title: str
    comment_count: int
    video_count: int
    like_sum: int
    score: float


class MarketDemandChannelOut(BaseModel):
    channel_id: str
    title: str


class MarketDemandThemeOut(BaseModel):
    theme_id: str
    family: str
    title: str
    channel_count: int
    comment_count_sum: int
    video_count_sum: int
    like_sum: int
    score_max: float
    cluster_ids: list[str]
    channels: list[MarketDemandChannelOut]
    generality: str
    insufficient_sample: bool = False
    clusters: list[MarketDemandClusterOut] = Field(default_factory=list)


class MarketDemandBoardOut(BaseModel):
    themes: list[MarketDemandThemeOut]
    pushback: list[MarketDemandClusterOut]
    taxonomy_version: str
    channels_with_demand: int
    theme_count: int


class MarketMapRowOut(BaseModel):
    row_id: str
    kind: str
    label: str
    family: str | None = None
    channel_count: int
    n: int
    demand: str
    supply: str
    supply_n_90d: int | None = None
    performance: str
    performance_median: float | None = None
    performance_n: int | None = None
    momentum: str
    saturation: str
    generality: str | None = None
    ref_id: str | None = None


class MarketMapOut(BaseModel):
    rows: list[MarketMapRowOut]
    taxonomy_version: str
    note: str


# --- Phase 7A Opportunities ---


class OpportunityRowOut(BaseModel):
    id: str
    title: str
    primary_source_kind: str
    primary_source_ref: str
    gap_kinds: list[str]
    angle_text: str | None = None
    demand_score: float | None = None
    performance_score: float | None = None
    supply_score: float | None = None
    saturation_risk: float | None = None
    momentum_score: float | None = None
    audience_gap_score: float | None = None
    emerging_signal_score: float | None = None
    novelty_score: float | None = None
    framework_fit: float | None = None
    packaging_fit: float | None = None
    evergreen_score: float | None = None
    timeliness_score: float | None = None
    opportunity_score: float | None = None
    confidence_score: float | None = None
    weight_profile: str
    generality: str | None = None
    channel_count: int
    evidence_n: int
    negatives: list[str]
    differentiation_notes: list[str] = []
    family_id: str | None = None
    is_family_primary: bool = True
    family_size: int = 1
    watched: bool = False
    taxonomy_version: str
    scoring_version: str
    calculated_at: datetime


class OpportunityListOut(BaseModel):
    items: list[OpportunityRowOut]
    total: int
    taxonomy_version: str
    scoring_version: str
    weight_profile: str
    note: str


class OpportunityEvidenceOut(BaseModel):
    id: str
    kind: str
    ref_id: str | None = None
    label: str | None = None
    meta: dict | None = None


class OpportunityHistoryOut(BaseModel):
    id: str
    calculated_at: datetime
    scoring_version: str
    weight_profile: str
    scores: dict


class OpportunityDetailOut(OpportunityRowOut):
    components_json: dict
    evidence: list[OpportunityEvidenceOut]
    history: list[OpportunityHistoryOut] = []
    family_members: list[OpportunityRowOut] = []


class OpportunityRecomputeOut(BaseModel):
    created: int
    updated: int = 0
    removed: int = 0
    weight_profile: str
    taxonomy_version: str
    scoring_version: str
    note: str


class OpportunityWatchBody(BaseModel):
    watched: bool


class OpportunityWatchOut(BaseModel):
    opportunity_id: str
    watched: bool


class OpportunityMapPointOut(BaseModel):
    id: str
    title: str
    demand: float | None = None
    supply: float | None = None
    opportunity_score: float | None = None
    confidence_score: float | None = None
    gap_kinds: list[str]


class OpportunityMapOut(BaseModel):
    points: list[OpportunityMapPointOut]
    taxonomy_version: str
    scoring_version: str
    note: str

