"""Phase 8A constants."""

from __future__ import annotations

PROJECT_STATUS_DRAFT = "draft"
PROJECT_STATUS_RESEARCHING = "researching"
PROJECT_STATUS_RESEARCH_READY = "research_ready"
PROJECT_STATUS_APPROVED_SCRIPT = "approved_for_script"
PROJECT_STATUS_SCRIPTING = "scripting"
PROJECT_STATUS_SCRIPT_READY = "script_ready"
PROJECT_STATUS_SCRIPT_APPROVED = "script_approved"
PROJECT_STATUS_VOICING = "voicing"
PROJECT_STATUS_VOICE_READY = "voice_ready"
PROJECT_STATUS_VOICE_APPROVED = "voice_approved"
PROJECT_STATUS_ARCHIVED = "archived"

RESEARCH_PENDING = "pending"
RESEARCH_RUNNING = "running"
RESEARCH_COMPLETED = "completed"
RESEARCH_FAILED = "failed"

SCRIPT_STATUS_PENDING = "pending"
SCRIPT_STATUS_GENERATING = "generating"
SCRIPT_STATUS_READY = "ready"
SCRIPT_STATUS_APPROVED = "approved"
SCRIPT_STATUS_FAILED = "failed"

VOICE_STATUS_PENDING = "pending"
VOICE_STATUS_GENERATING = "generating"
VOICE_STATUS_READY = "ready"
VOICE_STATUS_APPROVED = "approved"
VOICE_STATUS_FAILED = "failed"

REVISION_DRAFT = "draft"
REVISION_APPROVED = "approved"
REVISION_SUPERSEDED = "superseded"

VOICE_RUN_DRAFT = "draft"
VOICE_RUN_APPROVED = "approved"
VOICE_RUN_SUPERSEDED = "superseded"

BEAT_ROLES = frozenset({"hook", "setup", "evidence", "turn", "payoff", "transition"})

CLAIM_VERIFIED = "verified"
CLAIM_SUPPORTED = "supported_inference"
CLAIM_DISPUTED = "disputed"
CLAIM_UNSUPPORTED = "unsupported"
CLAIM_OUTDATED = "outdated"
CLAIM_SUPERSEDED = "superseded"
CLAIM_REJECTED = "rejected"

SCRIPT_USABLE_STATUSES = frozenset({CLAIM_VERIFIED, CLAIM_SUPPORTED})
CLAIM_INACTIVE_STATUSES = frozenset({CLAIM_SUPERSEDED, CLAIM_REJECTED})

# Freshness class — how the claim ages
FRESH_CLASS_HISTORICAL = "historical"
FRESH_CLASS_CURRENT_STAT = "current_statistic"
FRESH_CLASS_RECORD = "record_claim"
FRESH_CLASS_POLICY = "current_policy"
FRESH_CLASS_COMPANY = "current_company_activity"
FRESH_CLASS_INFERENCE = "inference"
FRESH_CLASS_OTHER = "other"

TIME_SENSITIVE_FRESHNESS_CLASSES = frozenset(
    {
        FRESH_CLASS_CURRENT_STAT,
        FRESH_CLASS_RECORD,
        FRESH_CLASS_POLICY,
        FRESH_CLASS_COMPANY,
    }
)

# Freshness status — result of revalidation
FRESH_STATUS_CURRENT = "current"
FRESH_STATUS_STALE = "stale"
FRESH_STATUS_UNCHECKED = "unchecked"
FRESH_STATUS_NA = "not_applicable"
FRESH_STATUS_SUPERSEDED = "superseded"

PROJECT_FRESHNESS_PASSED = "passed"
PROJECT_FRESHNESS_FAILED = "failed"
PROJECT_FRESHNESS_UNCHECKED = "unchecked"
PROJECT_FRESHNESS_RUNNING = "running"

PROMPT_CLAIM_FRESHNESS = "production_claim_freshness_v1"
PROMPT_CLAIM_BACKFILL = "production_claim_backfill_v1"
CLAIM_BACKFILL_NOTES_MAX_CHARS = 8000

PROMPT_RESEARCH_EXTRACT = "production_research_extract_v1"
PROMPT_CLAIMS = "production_claims_v1"
PROMPT_COMPETITOR_GAP = "production_competitor_gap_v1"
PROMPT_CREATIVE_BRIEF = "production_creative_brief_v1"
PROMPT_STORY_ARCHITECTURE = "production_story_architecture_v1"
PROMPT_SCRIPT_PACKAGE = "production_script_package_v1"
PROMPT_SCRIPT_ARCHITECT = "production_script_architect_v1"
PROMPT_SCRIPT_BEATS = "production_script_beats_v1"
PROMPT_SCRIPT_CHAPTER = "production_script_chapter_v1"
PROMPT_SCRIPT_STORY_EDIT = "production_script_story_edit_v1"
PROMPT_SCRIPT_RETENTION_EDIT = "production_script_retention_edit_v1"
PROMPT_SCRIPT_CRITIC = "production_script_critic_v1"
PROMPT_SCRIPT_REVISE = "production_script_revise_v1"
PROMPT_SCRIPT_CLAIM_CHECK = "production_script_claim_check_v1"
PROMPT_SCRIPT_ORIGINALITY = "production_script_originality_v1"
PROMPT_SCRIPT_VOICE = "production_script_voice_v1"
PROMPT_SCRIPT_TITLES = "production_script_titles_v1"
PROMPT_SCRIPT_EDITORIAL_REVISE = "production_script_editorial_revise_v1"

# Editorial revise notes (user-provided, topic-agnostic)
EDITORIAL_NOTES_MAX_CHARS = 12000

EXCERPT_MAX_CHARS = 2000
MAX_EXTERNAL_NEWS = 8
MIN_TITLE_OPTIONS = 3
MIN_THUMB_CONCEPTS = 2

# Manual topic → production entry
SOURCE_KIND_MANUAL = "manual"
MANUAL_TAXONOMY_VERSION = "manual-v1"
MANUAL_SCORING_VERSION = "manual-v1"
MANUAL_TITLE_MIN_LEN = 8
MANUAL_MAX_QUERIES = 5
MANUAL_MAX_NEWS_TOTAL = 12
MANUAL_MAX_ORGANIC_TOTAL = 12
MANUAL_YOUTUBE_QUERIES = 2
PROMPT_MANUAL_QUERY_PLAN = "production_manual_query_plan_v1"

# Long-form beat clamps (raised vs early 8B 5–120s / 4000 chars)
BEAT_SECONDS_MIN = 5
BEAT_SECONDS_MAX = 180
BEAT_NARRATION_MAX_CHARS = 8000

STORY_FUNCTION_TO_BEAT_ROLE = {
    "hook": "hook",
    "setup": "setup",
    "question": "setup",
    "evidence": "evidence",
    "explanation": "evidence",
    "human_story": "evidence",
    "complication": "turn",
    "contradiction": "turn",
    "reveal": "turn",
    "consequence": "turn",
    "transition": "transition",
    "payoff": "payoff",
}
