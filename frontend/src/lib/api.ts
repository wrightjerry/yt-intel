const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

let cachedAccessToken: string | null = null;

async function accessToken(): Promise<string | null> {
  if (process.env.NEXT_PUBLIC_AUTH_DISABLED === "true") {
    cachedAccessToken = null;
    return null;
  }
  try {
    const { createClient } = await import("@/lib/supabase/client");
    const supabase = createClient();
    const { data } = await supabase.auth.getSession();
    cachedAccessToken = data.session?.access_token ?? null;
    return cachedAccessToken;
  } catch {
    cachedAccessToken = null;
    return null;
  }
}

/** Turn FastAPI/JSON error bodies into a short human message (not raw JSON). */
export function formatApiError(text: string, status?: number): string {
  const trimmed = (text || "").trim();
  const fallback = status ? `Request failed (${status})` : "Request failed";
  if (!trimmed) return fallback;
  try {
    const data = JSON.parse(trimmed) as { detail?: unknown; message?: unknown };
    const detail = data.detail;
    if (typeof detail === "string" && detail.trim()) return detail.trim();
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return null;
        })
        .filter((p): p is string => Boolean(p && p.trim()));
      if (parts.length) return parts.join("; ");
    }
    if (typeof data.message === "string" && data.message.trim()) return data.message.trim();
  } catch {
    /* plain text body */
  }
  if (trimmed.startsWith("{") && trimmed.includes('"detail"')) {
    return fallback;
  }
  return trimmed;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = await accessToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${API}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (res.status === 401 && process.env.NEXT_PUBLIC_AUTH_DISABLED !== "true") {
    if (typeof window !== "undefined") window.location.href = "/login";
    throw new Error("Not authenticated");
  }
  if (!res.ok) {
    const text = await res.text();
    throw new Error(formatApiError(text, res.status));
  }
  return res.json();
}

export type Job = {
  id: string;
  job_type: string;
  status: string;
  channel_id: string | null;
  input_ref: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  attempts: number;
  item_count: number;
  skipped_count: number;
  progress: Record<string, unknown> | null;
};

export type ChannelListItem = {
  id: string;
  youtube_channel_id: string;
  title: string;
  thumbnail_url: string | null;
  subscriber_count: number | null;
  hidden_subscriber_count: boolean;
  video_count: number | null;
  view_count: number | null;
  last_ingested_at: string | null;
  ingested_video_count: number;
  latest_job_status: string | null;
};

export type ChannelOverview = {
  id: string;
  youtube_channel_id: string;
  title: string;
  description: string | null;
  custom_url: string | null;
  thumbnail_url: string | null;
  subscriber_count: number | null;
  hidden_subscriber_count: boolean;
  video_count: number | null;
  view_count: number | null;
  published_at: string | null;
  stats_collected_at: string | null;
  last_ingested_at: string | null;
  ingested_video_count: number;
  longform_count: number;
  shorts_count: number;
  median_views: number | null;
  mean_views: number | null;
  stddev_views: number | null;
  mad_views: number | null;
  upload_frequency_per_week: number | null;
  reference_group: string;
  calculation_version: string | null;
  transcript_complete?: number;
  transcript_excellent?: number;
  transcript_good?: number;
  transcript_usable?: number;
  transcript_unavailable?: number;
  transcript_poor?: number;
  transcript_failed?: number;
  transcript_pending?: number;
  transcript_missing?: number;
  transcript_coverage_pct?: number;
};

export type VideoRow = {
  id: string;
  youtube_video_id: string;
  title: string;
  thumbnail_url: string | null;
  published_at: string | null;
  duration_seconds: number | null;
  is_short: boolean;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  age_in_days: number | null;
  views_per_day: number | null;
  likes_per_1000_views: number | null;
  comments_per_1000_views: number | null;
  relative_performance: number | null;
  percentile_rank: number | null;
  performance_bucket: string | null;
  age_bucket: string | null;
  age_bucket_relative_performance: number | null;
  robust_z_score: number | null;
  subscriber_ratio: number | null;
  title_contains_question: boolean | null;
  title_contains_currency: boolean | null;
  content_format?: string | null;
  transcript_status?: string | null;
  transcript_quality?: string | null;
  transcript_coverage?: number | null;
  transcript_bucket?: string | null;
  transcript_job_status?: string | null;
  transcript_word_count?: number | null;
  transcript_quality_score?: number | null;
};

export type TranscriptCoverage = {
  video_count: number;
  longform_count: number;
  complete: number;
  excellent: number;
  good: number;
  usable: number;
  unavailable: number;
  poor: number;
  failed: number;
  pending: number;
  missing: number;
  pending_jobs: number;
  coverage_pct: number;
};

export type TranscriptChannelSummary = {
  id: string;
  youtube_channel_id: string;
  title: string;
  thumbnail_url: string | null;
  longform_count: number;
  complete: number;
  excellent: number;
  good: number;
  usable: number;
  unavailable: number;
  poor: number;
  failed: number;
  pending: number;
  missing: number;
  pending_jobs: number;
  coverage_pct: number;
  estimated_cost_usd: number;
};

export type TranscriptJob = Job & {
  video_title: string | null;
  youtube_video_id: string | null;
  quality_status: string | null;
  channel_title?: string | null;
};

export type CommentCoverage = {
  longform_count: number;
  collected: number;
  comments_disabled: number;
  failed: number;
  pending: number;
  missing: number;
  comment_count: number;
  coverage_pct: number;
};

export type CommentChannelSummary = CommentCoverage & {
  id: string;
  youtube_channel_id: string;
  title: string;
  thumbnail_url: string | null;
};

export type CommentVideoRow = {
  id: string;
  youtube_video_id: string;
  title: string;
  published_at: string | null;
  comment_count: number | null;
  stats_collected_at: string | null;
  collected_top_level: number;
  collected_replies: number;
  status: string;
  relative_performance: number | null;
  classified_count: number;
  classify_pending: number;
};

export type CommentOut = {
  id: string;
  youtube_comment_id: string;
  parent_youtube_id: string | null;
  author_display_name: string | null;
  text_raw: string;
  like_count: number;
  published_at: string | null;
  is_reply: boolean;
  reply_count: number;
  labels?: string[];
  topic?: string | null;
  question?: string | null;
  missing_info?: string | null;
  classify_state?: "labeled" | "none" | "not_sent";
  skip_reason?: string | null;
};

export type CommentClassifySummary = {
  stored: number;
  classified: number;
  labeled: number;
  none: number;
  not_sent: number;
  skip_reasons: Record<string, number>;
  labels: Record<string, number>;
  input_tokens: number | null;
  output_tokens: number | null;
  prompt_version: string | null;
  model: string | null;
};

export type CommentListOut = {
  comments: CommentOut[];
  summary: CommentClassifySummary;
};

export type ProviderRun = {
  id: string;
  provider: string;
  actor_id: string | null;
  videos_requested: number;
  videos_successful: number;
  videos_failed: number;
  runtime_seconds: number | null;
  estimated_cost_usd: number | null;
  retrieved_at: string;
  provider_run_id: string | null;
};

export type TranscriptUsage = {
  run_count: number;
  videos_requested: number;
  videos_successful: number;
  videos_failed: number;
  estimated_cost_usd: number;
  last_retrieved_at: string | null;
  runs: ProviderRun[];
};

export type TranscriptSegment = {
  segment_index: number;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  text: string;
};

export type TranscriptOut = {
  id: string;
  video_id: string;
  provider: string;
  provider_actor_id: string | null;
  language: string | null;
  transcript_type: string | null;
  is_auto_generated: boolean | null;
  status: string;
  full_text: string | null;
  word_count: number | null;
  segment_count: number | null;
  retrieved_at: string | null;
  quality_score: number | null;
  quality_status: string | null;
  coverage_ratio: number | null;
  quality_details: Record<string, unknown> | null;
  parser_version: string | null;
  keywords: string[] | null;
  categories: string[] | null;
  segments: TranscriptSegment[];
};

export type VideoDetail = {
  id: string;
  youtube_video_id: string;
  channel_id: string;
  title: string;
  description: string | null;
  thumbnail_url: string | null;
  published_at: string | null;
  duration_seconds: number | null;
  is_short: boolean;
  content_format: string;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  default_language: string | null;
  default_audio_language: string | null;
  transcript: TranscriptOut | null;
};

export type DemandClusterRow = {
  id: string;
  family: string;
  title: string;
  comment_count: number;
  video_count: number;
  like_sum: number;
  score: number;
};

export type DemandClusterComment = CommentOut & {
  video_id: string;
  video_title: string | null;
};

export type DemandClusterDetail = {
  cluster: DemandClusterRow;
  wordings: string[];
  comments: DemandClusterComment[];
};

export type DemandBoard = {
  families: Record<string, number>;
  clusters: DemandClusterRow[];
  built_at: string | null;
  model: string | null;
  version: string | null;
};

export type FrameworkCoverage = {
  eligible: number;
  analyzed: number;
  chunks_ready?: number;
  missing: number;
  pending: number;
  failed: number;
  total_cost_usd?: number;
  analysis_version: string;
  prompt_version?: string | null;
};

export type ThumbnailCoverage = {
  eligible: number;
  stored: number;
  analyzed: number;
  missing: number;
  failed: number;
  unavailable: number;
  pending: number;
};

export type ThumbnailVideoRow = {
  id: string;
  youtube_video_id: string;
  title: string;
  thumbnail_url: string | null;
  published_at: string | null;
  relative_performance: number | null;
  performance_bucket: string | null;
  asset_status: string;
  asset_id: string | null;
  width: number | null;
  height: number | null;
  image_hash: string | null;
  version: number | null;
};

export type ThumbnailInspectListRow = {
  id: string;
  youtube_video_id: string;
  title: string;
  published_at: string | null;
  relative_performance: number | null;
  performance_bucket: string | null;
  analysis_status: string;
  asset_id: string | null;
};

export type ThumbnailInspectDetail = {
  video_id: string;
  youtube_video_id: string;
  title: string;
  published_at: string | null;
  relative_performance: number | null;
  performance_bucket: string | null;
  analysis_status: string;
  asset_id: string | null;
  width: number | null;
  height: number | null;
  image_hash: string | null;
  version: number | null;
  visible_text: string | null;
  text_density: string | null;
  text_word_count: number | null;
  numbers_present: boolean | null;
  currency_present: boolean | null;
  percent_present: boolean | null;
  face_present: boolean | null;
  face_count: number | null;
  logo_present: boolean | null;
  brand_count: number | null;
  primary_brands: string[];
  primary_subject: string | null;
  secondary_subjects: string[];
  layout: string | null;
  split_screen: boolean | null;
  visual_conflict: string | null;
  primary_emotion: string | null;
  secondary_emotions: string[];
  primary_archetype: string | null;
  secondary_archetype: string | null;
  title_thumb_relationship: string | null;
  confidence: number | null;
  evidence_notes: string | null;
  model: string | null;
  prompt_version: string | null;
  cost_usd: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
};

export type ThumbnailCohortVideoRow = {
  id: string;
  title: string;
  relative_performance: number | null;
  performance_bucket: string | null;
  asset_id: string | null;
  face_present: boolean;
  logo_present: boolean;
  numbers_present: boolean;
  currency_present: boolean;
  text_word_count: number;
  text_density: string | null;
  primary_archetype: string | null;
  layout: string | null;
  primary_emotion: string | null;
  visual_conflict: string | null;
  title_thumb_relationship: string | null;
  overlap_score: number;
  visible_text: string | null;
};

export type ThumbnailCohortColumn = {
  n: number;
  face_rate: number | null;
  logo_rate: number | null;
  number_rate: number | null;
  currency_rate: number | null;
  median_text_words: number | null;
  top_text_density: string | null;
  top_text_density_share: number | null;
  top_archetype: string | null;
  top_archetype_share: number | null;
  top_layout: string | null;
  top_layout_share: number | null;
  top_emotion: string | null;
  top_emotion_share: number | null;
  conflict_rate: number | null;
  top_title_rel: string | null;
  top_title_rel_share: number | null;
  median_overlap: number | null;
  videos: ThumbnailCohortVideoRow[];
};

export type ThumbnailCohortsOut = {
  channel_id: string;
  prompt_version: string;
  model: string;
  cohorts: Record<string, ThumbnailCohortColumn>;
};

export type FrameworkCohortVideoRow = {
  id: string;
  title: string;
  relative_performance: number | null;
  performance_bucket: string | null;
  hook_seconds: number | null;
  archetype: string;
  hook_devices: string[];
  first_stake_start: number | null;
};

export type FrameworkCohortColumn = {
  n: number;
  median_hook_seconds: number | null;
  top_archetype: string | null;
  top_archetype_share: number | null;
  top_hook_device: string | null;
  top_hook_device_share: number | null;
  median_first_stake_start: number | null;
  videos: FrameworkCohortVideoRow[];
};

export type FrameworkCohortsOut = {
  channel_id: string;
  prompt_version: string;
  cohorts: {
    breakout: FrameworkCohortColumn;
    normal: FrameworkCohortColumn;
    under: FrameworkCohortColumn;
  };
};

export type FrameworkTitlesVideoRow = {
  id: string;
  title: string;
  relative_performance: number | null;
  performance_bucket: string | null;
  formula: string;
  alignment: string;
  archetype: string;
  title_word_count: number | null;
  has_question: boolean;
};

export type FrameworkTitlesColumn = {
  n: number;
  top_formula: string | null;
  top_formula_share: number | null;
  alignment_rate: number | null;
  mismatch_n: number;
  median_title_words: number | null;
  question_rate: number | null;
  videos: FrameworkTitlesVideoRow[];
};

export type FrameworkTitlesOut = {
  channel_id: string;
  formula_version: string;
  cohorts: {
    breakout: FrameworkTitlesColumn;
    normal: FrameworkTitlesColumn;
    under: FrameworkTitlesColumn;
  };
};

export type FrameworkVideoRow = {
  id: string;
  youtube_video_id: string;
  title: string;
  published_at: string | null;
  duration_seconds: number | null;
  relative_performance: number | null;
  performance_bucket: string | null;
  transcript_quality: string | null;
  analysis_status: string;
  chunk_count: number;
  cost_usd: number | null;
  last_run_at: string | null;
  analyzed: boolean;
  archetype?: string | null;
};

export type FrameworkStructureListRow = {
  id: string;
  title: string;
  relative_performance: number | null;
  performance_bucket: string | null;
  structure_status: string;
  archetype: string | null;
};

export type FrameworkStructureDetail = {
  video: {
    id: string;
    title: string;
    published_at: string | null;
    duration_seconds: number | null;
    view_count: number | null;
    relative_performance: number | null;
    performance_bucket: string | null;
  };
  status: string;
  summary: {
    archetype: string;
    archetype_rationale: string;
    model: string;
    prompt_version: string;
    cost_usd: number | null;
    timing: {
      first_stake_start: number | null;
      first_stake_end: number | null;
      conflict_peak_start: number | null;
      conflict_peak_end: number | null;
      reveal_start: number | null;
      reveal_end: number | null;
    };
  } | null;
  sections: {
    section_index: number;
    role: string;
    start_seconds: number;
    end_seconds: number;
    pct_duration: number | null;
    function_text: string;
    devices: string[];
    evidence_quote: string;
    evidence_start: number | null;
    evidence_end: number | null;
  }[];
};

export const api = {
  quota: () =>
    request<{
      used_units: number;
      daily_budget: number;
      remaining_estimate: number;
      project_used_units: number;
      project_daily_budget: number;
      project_remaining_estimate: number;
      block_reason: "workspace" | "project" | null;
    }>("/api/quota"),
  channels: () => request<ChannelListItem[]>("/api/channels"),
  addChannel: (input: string) => request<Job>("/api/channels", { method: "POST", body: JSON.stringify({ input }) }),
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  openJobs: (limit = 50) => request<TranscriptJob[]>(`/api/jobs/open?limit=${limit}`),
  ingestJobs: (id: string) => request<TranscriptJob[]>(`/api/channels/${id}/ingest/jobs?limit=40`),
  clearIngestJobs: (id: string) =>
    request<{ cleared: number }>(`/api/channels/${id}/ingest/jobs/clear`, { method: "POST" }),
  overview: (id: string) => request<ChannelOverview>(`/api/channels/${id}`),
  videos: (id: string, params: Record<string, string | number | boolean | undefined>) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") q.set(k, String(v));
    });
    return request<{ items: VideoRow[]; total: number; reference_group: string }>(
      `/api/channels/${id}/videos?${q.toString()}`
    );
  },
  refresh: (id: string) => request<Job>(`/api/channels/${id}/refresh`, { method: "POST" }),
  archive: (id: string) => request<{ id: string; archived: boolean }>(`/api/channels/${id}/archive`, { method: "POST" }),
  deleteChannel: (id: string) =>
    request<{ id: string; deleted: boolean }>(`/api/channels/${id}`, { method: "DELETE" }),
  transcriptCoverage: (id: string) => request<TranscriptCoverage>(`/api/channels/${id}/transcripts/coverage`),
  transcriptsOverview: () => request<TranscriptChannelSummary[]>("/api/transcripts/overview"),
  transcriptJobs: (id: string) => request<TranscriptJob[]>(`/api/channels/${id}/transcripts/jobs?limit=200`),
  clearTranscriptJobs: (id: string) =>
    request<{ cleared: number }>(`/api/channels/${id}/transcripts/jobs/clear`, { method: "POST" }),
  transcriptUsage: (id: string) => request<TranscriptUsage>(`/api/channels/${id}/transcripts/usage?limit=200`),
  fetchTranscripts: (
    id: string,
    body: { mode: string; video_ids?: string[]; force?: boolean; limit?: number; pick?: string }
  ) =>
    request<{ enqueued: number; job_ids: string[] }>(`/api/channels/${id}/transcripts/fetch`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  video: (id: string) => request<VideoDetail>(`/api/videos/${id}`),
  fetchVideoTranscript: (id: string) =>
    request<{ enqueued: number; job_ids: string[] }>(`/api/videos/${id}/transcript/fetch`, { method: "POST" }),
  commentsOverview: () => request<CommentChannelSummary[]>("/api/comments/overview"),
  commentsCoverage: (id: string) => request<CommentCoverage>(`/api/channels/${id}/comments/coverage`),
  commentJobs: (id: string) => request<TranscriptJob[]>(`/api/channels/${id}/comments/jobs?limit=200`),
  clearCommentJobs: (id: string) =>
    request<{ cleared: number }>(`/api/channels/${id}/comments/jobs/clear`, { method: "POST" }),
  commentVideos: (id: string, status?: string) => {
    const q = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<CommentVideoRow[]>(`/api/channels/${id}/comments/videos${q}`);
  },
  videoComments: (id: string) => request<CommentListOut>(`/api/videos/${id}/comments?limit=5000`),
  fetchComments: (
    id: string,
    body: {
      target: string;
      policy: string;
      video_ids?: string[];
      force?: boolean;
      limit?: number;
      published_after?: string;
      published_before?: string;
    }
  ) =>
    request<{ enqueued: number; job_ids: string[] }>(`/api/channels/${id}/comments/fetch`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  refreshCommentCounts: (id: string, video_ids?: string[]) =>
    request<{ updated: number; requested: number }>(`/api/channels/${id}/comments/refresh-counts`, {
      method: "POST",
      body: JSON.stringify({ video_ids: video_ids && video_ids.length ? video_ids : undefined }),
    }),
  classifyComments: (id: string, video_ids: string[], force = false) =>
    request<{ enqueued: number; job_ids: string[] }>(`/api/channels/${id}/comments/classify`, {
      method: "POST",
      body: JSON.stringify({ video_ids, force }),
    }),
  demandBoard: (id: string, family?: string) => {
    const q = family ? `?family=${encodeURIComponent(family)}` : "";
    return request<DemandBoard>(`/api/channels/${id}/comments/demand${q}`);
  },
  demandCluster: (id: string, clusterId: string) =>
    request<DemandClusterDetail>(`/api/channels/${id}/comments/demand/clusters/${clusterId}`),
  buildDemand: (id: string) =>
    request<{ enqueued: number; job_ids: string[] }>(`/api/channels/${id}/comments/demand`, { method: "POST" }),
  frameworksCoverage: (id: string) => request<FrameworkCoverage>(`/api/channels/${id}/frameworks/coverage`),
  frameworksCohorts: (id: string) => request<FrameworkCohortsOut>(`/api/channels/${id}/frameworks/cohorts`),
  frameworksTitles: (id: string) => request<FrameworkTitlesOut>(`/api/channels/${id}/frameworks/titles`),
  frameworksVideos: (id: string) => request<FrameworkVideoRow[]>(`/api/channels/${id}/frameworks/videos`),
  frameworksStructureVideos: (id: string) =>
    request<FrameworkStructureListRow[]>(`/api/channels/${id}/frameworks/structure/videos`),
  frameworksStructure: (id: string, videoId: string) =>
    request<FrameworkStructureDetail>(
      `/api/channels/${id}/frameworks/structure?video_id=${encodeURIComponent(videoId)}`
    ),
  frameworksJobs: (id: string) => request<TranscriptJob[]>(`/api/channels/${id}/frameworks/jobs?limit=200`),
  clearFrameworkJobs: (id: string) =>
    request<{ cleared: number }>(`/api/channels/${id}/frameworks/jobs/clear`, { method: "POST" }),
  analyzeFrameworks: (
    id: string,
    body: { mode: string; stage?: "chunks" | "structure"; video_ids?: string[]; force?: boolean }
  ) =>
    request<{ enqueued: number; job_ids: string[]; video_ids: string[]; mode: string; stage?: string }>(
      `/api/channels/${id}/frameworks/analyze`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),
  thumbnailsCoverage: (id: string) => request<ThumbnailCoverage>(`/api/channels/${id}/thumbnails/coverage`),
  thumbnailsVideos: (id: string) => request<ThumbnailVideoRow[]>(`/api/channels/${id}/thumbnails/videos`),
  thumbnailsJobs: (id: string) => request<TranscriptJob[]>(`/api/channels/${id}/thumbnails/jobs?limit=200`),
  clearThumbnailJobs: (id: string) =>
    request<{ cleared: number }>(`/api/channels/${id}/thumbnails/jobs/clear`, { method: "POST" }),
  acquireThumbnails: (id: string, body: { mode: string; video_ids?: string[]; force?: boolean }) =>
    request<{ enqueued: number; job_ids: string[]; video_ids: string[]; mode: string }>(
      `/api/channels/${id}/thumbnails/acquire`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  analyzeThumbnails: (id: string, body: { mode: string; video_ids?: string[]; force?: boolean }) =>
    request<{ enqueued: number; job_ids: string[]; video_ids: string[]; mode: string }>(
      `/api/channels/${id}/thumbnails/analyze`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  thumbnailsInspectVideos: (id: string) =>
    request<ThumbnailInspectListRow[]>(`/api/channels/${id}/thumbnails/inspect/videos`),
  thumbnailsInspect: (id: string, videoId: string) =>
    request<ThumbnailInspectDetail>(
      `/api/channels/${id}/thumbnails/inspect?video_id=${encodeURIComponent(videoId)}`
    ),
  thumbnailsCohorts: (id: string) =>
    request<ThumbnailCohortsOut>(`/api/channels/${id}/thumbnails/cohorts`),
  thumbnailAssetImageUrl: (channelId: string, assetId: string) => {
    const base = `${API}/api/channels/${channelId}/thumbnails/assets/${assetId}/image`;
    if (!cachedAccessToken) return base;
    return `${base}?access_token=${encodeURIComponent(cachedAccessToken)}`;
  },
};
