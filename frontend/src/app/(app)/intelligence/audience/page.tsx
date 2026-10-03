"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  type CommentChannelSummary,
  type CommentClassifySummary,
  type CommentCoverage,
  type CommentOut,
  type CommentVideoRow,
  type DemandBoard,
  type DemandClusterDetail,
  type TranscriptJob,
} from "@/lib/api";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { ChannelSelect, PageHero, SubTabNav } from "@/components/PageHero";
import { WorkflowGate } from "@/components/WorkflowGate";
import { audiencePollPlan } from "@/lib/audienceWatch";
import { fmtDate, fmtInt, fmtRatio, qualityClass } from "@/lib/format";

const TICK_COUNTS = [10, 20, 30];
const LABEL_COPY: Record<string, string> = {
  topic_request: "request",
  question: "question",
  missing_info: "missing",
  correction: "correction",
  disagreement: "disagree",
  insider_claim: "insider",
};
const SKIP_COPY: Record<string, string> = {
  too_short: "too short",
  no_letters: "emoji / no letters",
  reply: "low-like reply",
  over_cap: "over cap",
  not_classified: "not classified yet",
};

type CommentFilter = "all" | "labeled" | "none" | "not_sent" | `label:${string}`;
type AudienceTab = "collect" | "insights" | "demand";
type DemandFamily = "request" | "question" | "missing" | "pushback";
type ClassifyFilter = "" | "unclassified" | "classified";

const FAMILY_COPY: Record<DemandFamily, string> = {
  request: "Requests",
  question: "Questions",
  missing: "Missing",
  pushback: "Pushback",
};

const OPEN_JOB = new Set(["pending", "running", "retrying", "failed"]);

function sortJobsForQueue(jobs: TranscriptJob[]): TranscriptJob[] {
  return [...jobs].sort((a, b) => {
    const aOpen = OPEN_JOB.has(a.status) ? 0 : 1;
    const bOpen = OPEN_JOB.has(b.status) ? 0 : 1;
    if (aOpen !== bOpen) return aOpen - bOpen;
    const rank: Record<string, number> = { running: 0, retrying: 1, pending: 2, failed: 3 };
    return (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
  });
}

function storedCommentCount(v: CommentVideoRow): number {
  return (v.collected_top_level || 0) + (v.collected_replies || 0);
}

function isFullyClassified(v: CommentVideoRow): boolean {
  return storedCommentCount(v) > 0 && (v.classify_pending ?? 0) === 0;
}

function needsClassify(v: CommentVideoRow): boolean {
  return (v.classify_pending ?? 0) > 0;
}

function newestMissingIds(rows: CommentVideoRow[], n: number): string[] {
  return [...rows]
    .filter((v) => v.status === "missing")
    .sort((a, b) => (b.published_at || "").localeCompare(a.published_at || ""))
    .slice(0, n)
    .map((v) => v.id);
}

function matchesCommentFilter(comment: CommentOut, filter: CommentFilter): boolean {
  if (filter === "all") return true;
  if (filter === "labeled") return comment.classify_state === "labeled";
  if (filter === "none") return comment.classify_state === "none";
  if (filter === "not_sent") return comment.classify_state === "not_sent";
  if (filter.startsWith("label:")) {
    return (comment.labels || []).includes(filter.slice("label:".length));
  }
  return true;
}

function classifyJobLine(job: TranscriptJob): string {
  const progress = job.progress || {};
  const thisJob = Number(progress.classified || 0);
  const toDo = Number(progress.to_classify || 0);
  if (job.status === "running" && toDo > 0) {
    return `${fmtInt(thisJob)} / ${fmtInt(toDo)} this job`;
  }
  return `${fmtInt(job.item_count)} classified · ${fmtInt(job.skipped_count)} not sent`;
}

function jobTokenLine(job: TranscriptJob): string | null {
  const progress = job.progress || {};
  const input = Number(progress.input_tokens || 0);
  const output = Number(progress.output_tokens || 0);
  if (!input && !output) return null;
  return `${fmtInt(input)} in · ${fmtInt(output)} out`;
}

const BUCKETS: { key: string; label: string; coverageKey: keyof CommentCoverage }[] = [
  { key: "", label: "All long-form", coverageKey: "longform_count" },
  { key: "missing", label: "Missing", coverageKey: "missing" },
  { key: "collected", label: "Collected", coverageKey: "collected" },
  { key: "comments_disabled", label: "Disabled", coverageKey: "comments_disabled" },
  { key: "failed", label: "Failed", coverageKey: "failed" },
];

export default function AudienceRoute() {
  return (
    <Suspense fallback={<p className="text-mute">Loading…</p>}>
      <AudiencePage />
    </Suspense>
  );
}

function AudiencePage() {
  const search = useSearchParams();
  const router = useRouter();
  const channelId = search.get("channel") || "";
  const status = search.get("status") || "";
  const rawTab = search.get("tab");
  const tab: AudienceTab = rawTab === "insights" || rawTab === "demand" ? rawTab : "collect";
  const videoId = search.get("video") || "";
  const clusterId = search.get("cluster") || "";

  const [overview, setOverview] = useState<CommentChannelSummary[]>([]);
  const [coverage, setCoverage] = useState<CommentCoverage | null>(null);
  const [videos, setVideos] = useState<CommentVideoRow[]>([]);
  const [jobs, setJobs] = useState<TranscriptJob[]>([]);
  const [comments, setComments] = useState<CommentOut[]>([]);
  const [classifySummary, setClassifySummary] = useState<CommentClassifySummary | null>(null);
  const [commentFilter, setCommentFilter] = useState<CommentFilter>("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [watching, setWatching] = useState(false);
  const loadSeq = useRef(0);
  const [refreshing, setRefreshing] = useState(false);
  const [demandFamily, setDemandFamily] = useState<DemandFamily>("request");
  const [demandBoard, setDemandBoard] = useState<DemandBoard | null>(null);
  const [demandDetail, setDemandDetail] = useState<DemandClusterDetail | null>(null);
  const [demandBusy, setDemandBusy] = useState(false);
  const [classifyFilter, setClassifyFilter] = useState<ClassifyFilter>("");

  const channel = overview.find((c) => c.id === channelId) ?? null;
  const counts = useMemo(() => coverage ?? channel, [coverage, channel]);
  const fetchVideos = useMemo(
    () => (status ? videos.filter((v) => v.status === status) : videos),
    [videos, status]
  );
  const classifyCounts = useMemo(
    () => ({
      all: fetchVideos.length,
      unclassified: fetchVideos.filter(needsClassify).length,
      classified: fetchVideos.filter(isFullyClassified).length,
    }),
    [fetchVideos]
  );
  const tableVideos = useMemo(() => {
    if (classifyFilter === "unclassified") return fetchVideos.filter(needsClassify);
    if (classifyFilter === "classified") return fetchVideos.filter(isFullyClassified);
    return fetchVideos;
  }, [fetchVideos, classifyFilter]);
  const collectedVideos = useMemo(
    () => videos.filter((v) => v.status === "collected"),
    [videos]
  );
  const openVideo = videos.find((v) => v.id === videoId) ?? null;
  const visibleComments = useMemo(
    () => comments.filter((c) => matchesCommentFilter(c, commentFilter)),
    [comments, commentFilter]
  );

  function setParams(next: {
    channel?: string;
    status?: string;
    tab?: AudienceTab;
    video?: string | null;
    cluster?: string | null;
  }) {
    const p = new URLSearchParams();
    const ch = next.channel === undefined ? channelId : next.channel;
    const st = next.status === undefined ? status : next.status;
    const tb = next.tab === undefined ? tab : next.tab;
    const vid = next.video === undefined ? videoId : next.video || "";
    const cl = next.cluster === undefined ? clusterId : next.cluster || "";
    if (ch) p.set("channel", ch);
    if (tb === "insights" || tb === "demand") p.set("tab", tb);
    if (st) p.set("status", st);
    if (vid) p.set("video", vid);
    if (cl) p.set("cluster", cl);
    router.replace(p.toString() ? `/intelligence/audience?${p.toString()}` : "/intelligence/audience");
  }

  async function loadOverview() {
    setOverview(await api.commentsOverview());
  }

  async function loadChannel(id: string) {
    const seq = ++loadSeq.current;
    const [cov, vid, jobList] = await Promise.all([
      api.commentsCoverage(id),
      api.commentVideos(id),
      api.commentJobs(id),
    ]);
    if (seq !== loadSeq.current) {
      return { jobs: jobList, stale: true as const };
    }
    setCoverage(cov);
    setVideos(vid);
    setJobs(jobList);
    if (jobList.some((j) => ["pending", "running", "retrying"].includes(j.status))) {
      setWatching(true);
    }
    return { jobs: jobList, stale: false as const };
  }

  async function loadComments(id: string) {
    const data = await api.videoComments(id);
    setComments(data.comments);
    setClassifySummary(data.summary);
    setCommentFilter(data.summary.classified > 0 ? "labeled" : "all");
  }

  async function loadDemand(id: string, family: DemandFamily, selectedCluster: string) {
    const board = await api.demandBoard(id, family);
    setDemandBoard(board);
    const pick = selectedCluster && board.clusters.some((c) => c.id === selectedCluster)
      ? selectedCluster
      : board.clusters[0]?.id || "";
    if (pick && pick !== selectedCluster) {
      setParams({ tab: "demand", cluster: pick });
      return;
    }
    if (pick) {
      setDemandDetail(await api.demandCluster(id, pick));
    } else {
      setDemandDetail(null);
    }
  }

  useEffect(() => {
    loadOverview().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  useEffect(() => {
    if (!channelId) {
      setCoverage(null);
      setVideos([]);
      setJobs([]);
      return;
    }
    loadChannel(channelId).catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channelId]);

  useEffect(() => {
    setSelected(new Set());
    setClassifyFilter("");
  }, [channelId]);

  // Keep ticks in sync with the active Collect filter (e.g. All → Missing).
  useEffect(() => {
    setSelected((prev) => {
      if (prev.size === 0 || videos.length === 0) return prev;
      let pool = status ? videos.filter((v) => v.status === status) : videos;
      if (classifyFilter === "unclassified") pool = pool.filter(needsClassify);
      if (classifyFilter === "classified") pool = pool.filter(isFullyClassified);
      const allowed = new Set(pool.map((v) => v.id));
      const next = new Set([...prev].filter((id) => allowed.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [status, classifyFilter, videos]);

  useEffect(() => {
    if (tab !== "insights" || !videoId) {
      if (!videoId) {
        setComments([]);
        setClassifySummary(null);
      }
      return;
    }
    loadComments(videoId).catch((e) => setError(e instanceof Error ? e.message : "Failed to load comments"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, videoId]);

  useEffect(() => {
    if (tab !== "insights" || videoId || collectedVideos.length === 0) return;
    setParams({ tab: "insights", video: collectedVideos[0].id });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, videoId, collectedVideos]);

  useEffect(() => {
    if (tab !== "demand" || !channelId) return;
    loadDemand(channelId, demandFamily, clusterId).catch((e) =>
      setError(e instanceof Error ? e.message : "Failed to load demand")
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, channelId, demandFamily, clusterId]);

  useEffect(() => {
    if (!watching || !channelId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    async function tick() {
      try {
        const result = await loadChannel(channelId);
        if (cancelled) return;
        if (result.stale) {
          timer = setTimeout(tick, 2000);
          return;
        }
        await loadOverview();
        if (cancelled) return;
        const plan = audiencePollPlan({ jobs: result.jobs, tab, videoId });
        if (plan.reloadInsights) {
          const data = await api.videoComments(videoId);
          if (cancelled) return;
          setComments(data.comments);
          setClassifySummary(data.summary);
        }
        if (plan.reloadDemand) {
          await loadDemand(channelId, demandFamily, clusterId);
          if (cancelled) return;
        }
        if (!plan.keepWatching) {
          setWatching(false);
          setMsg(null);
          return;
        }
      } catch {
        /* keep polling */
      }
      if (!cancelled) timer = setTimeout(tick, 2000);
    }

    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watching, channelId, tab, videoId, demandFamily, clusterId]);

  async function buildDemand() {
    if (!channelId) return;
    setMsg(null);
    setDemandBusy(true);
    try {
      const res = await api.buildDemand(channelId);
      setMsg(res.enqueued ? "Building demand clusters…" : "Demand job already running.");
      if (res.enqueued > 0) setWatching(true);
      await loadChannel(channelId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Demand failed");
    } finally {
      setDemandBusy(false);
    }
  }

  async function classify() {
    if (!channelId || selected.size === 0) return;
    setMsg(null);
    try {
      const res = await api.classifyComments(channelId, [...selected]);
      setMsg(
        res.enqueued
          ? `Enqueued ${res.enqueued} classify job${res.enqueued === 1 ? "" : "s"}${
              selected.size > 30 ? ` (cap 30 per click; ${selected.size - 30} still ticked)` : ""
            }`
          : "Nothing new to classify — already labeled, or tick collected videos."
      );
      if (res.enqueued > 0) setWatching(true);
      await loadChannel(channelId);
      await loadOverview();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Classify failed");
    }
  }

  async function enqueue() {
    if (!channelId || selected.size === 0) return;
    setMsg(null);
    try {
      const res = await api.fetchComments(channelId, {
        target: "selected",
        policy: "all",
        video_ids: [...selected],
        // Skip already collected / comments_disabled unless we add an explicit re-fetch control.
        force: false,
        limit: Math.min(selected.size, 30),
      });
      setMsg(
        res.enqueued
          ? `Enqueued ${res.enqueued} comment job${res.enqueued === 1 ? "" : "s"}${
              selected.size > 30 ? ` (cap 30 per click; ${selected.size - 30} still ticked)` : ""
            }`
          : "Nothing new to fetch — already collected, disabled, or still queued."
      );
      if (res.enqueued > 0) setWatching(true);
      await loadChannel(channelId);
      await loadOverview();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Fetch failed");
    }
  }

  async function tickNextMissing(n: number) {
    if (!channelId) return;
    setMsg(null);
    try {
      const ids = newestMissingIds(videos, n);
      setSelected(new Set(ids));
      if (status !== "missing") setParams({ status: "missing", tab: "collect" });
      setMsg(
        ids.length
          ? `Ticked ${ids.length} newest missing. Press Fetch comments to start.`
          : "No missing videos to tick."
      );
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not load missing videos");
    }
  }

  async function clearSettledJobs() {
    if (!channelId) return;
    setMsg(null);
    try {
      const res = await api.clearCommentJobs(channelId);
      setMsg(
        res.cleared
          ? `Cleared ${res.cleared} settled job${res.cleared === 1 ? "" : "s"}.`
          : "Nothing settled to clear."
      );
      await loadChannel(channelId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Clear failed");
    }
  }

  async function refreshCounts() {
    if (!channelId) return;
    setMsg(null);
    setRefreshing(true);
    try {
      const ids = selected.size ? [...selected] : undefined;
      const res = await api.refreshCommentCounts(channelId, ids);
      setMsg(
        `Updated YouTube counts for ${res.updated} video${res.updated === 1 ? "" : "s"}${
          ids ? "" : " (all long-form)"
        }`
      );
      await loadChannel(channelId);
      await loadOverview();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <div className="page-enter space-y-8 sm:space-y-10">
      <PageHero
        title="Audience"
        description={
          <>
            Collect stores comments. Insights labels one video. Demand ranks recurring asks across
            the channel. Independent of Transcripts and Frameworks.
          </>
        }
        needs={["Competitors ingest", "Collect comments", "Insights / Demand"]}
      />

      {error && (
        <div className="border border-rust/50 bg-rust/10 px-4 py-3 text-sm" role="alert">
          {error}
        </div>
      )}

      {overview.length === 0 && !error && (
        <WorkflowGate
          title="Ingest a channel first"
          body="Audience tools need stored long-form videos. Add a competitor on Competitors, then collect comments here."
          href="/intelligence/competitors"
          cta="Go to Competitors"
        />
      )}

      <ChannelSelect
        value={channelId}
        onChange={(id) => setParams({ channel: id, status: "", video: null })}
        options={overview.map((c) => ({
          id: c.id,
          label: `${c.title} · ${c.coverage_pct.toFixed(1)}% · ${c.missing} missing`,
        }))}
      />

      {!channelId && overview.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {overview.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setParams({ channel: c.id, tab: "collect", video: null })}
              className="flex items-start gap-4 border border-line/90 bg-ink/30 p-4 text-left transition hover:border-amber/50 hover:bg-amber/[0.04]"
            >
              <ChannelAvatar src={c.thumbnail_url} title={c.title} size={48} />
              <div className="min-w-0 flex-1">
                <div className="font-medium text-paper">{c.title}</div>
                <p className="mt-1 font-mono text-[11px] text-mute">
                  {c.collected} collected · {c.missing} missing · {fmtInt(c.comment_count)} comments
                </p>
                <div className="mt-2 h-1 overflow-hidden bg-line/80">
                  <div className="h-full bg-amber/80" style={{ width: `${Math.min(c.coverage_pct, 100)}%` }} />
                </div>
                <p className="mt-2 font-mono text-xs text-amber">
                  {c.coverage_pct.toFixed(1)}% videos with comments
                </p>
              </div>
            </button>
          ))}
        </div>
      )}

      {channelId && counts && (
        <>
          <section className="flex flex-wrap items-end justify-between gap-4 border border-line/90 bg-gradient-to-r from-amber/[0.05] to-transparent px-4 py-4 sm:px-5">
            <div>
              <h2 className="text-xl font-medium text-paper">{channel?.title ?? "Channel"}</h2>
              <p className="mt-1 font-mono text-[11px] tracking-[0.06em] text-mute">
                {fmtInt(counts.longform_count)} long-form · {fmtInt(counts.comment_count)} comments
                stored · {fmtInt(counts.pending)} jobs
              </p>
            </div>
            <div className="text-right">
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-mute">Coverage</p>
              <p className="font-mono text-2xl text-amber">{counts.coverage_pct.toFixed(1)}%</p>
            </div>
          </section>

          <SubTabNav
            tabs={[
              { key: "collect", label: "Collect" },
              { key: "insights", label: "Insights" },
              { key: "demand", label: "Demand" },
            ]}
            active={tab}
            onChange={(key) => setParams({ tab: key })}
          />

          {tab === "collect" && (
            <CollectTab
              counts={counts}
              status={status}
              classifyFilter={classifyFilter}
              classifyCounts={classifyCounts}
              tableVideos={tableVideos}
              selected={selected}
              setSelected={setSelected}
              jobs={jobs}
              msg={msg}
              watching={watching}
              refreshing={refreshing}
              onStatus={(key) => setParams({ status: key, tab: "collect" })}
              onClassifyFilter={setClassifyFilter}
              onTick={tickNextMissing}
              onFetch={enqueue}
              onClassify={classify}
              onRefresh={refreshCounts}
              onClear={clearSettledJobs}
              onOpen={(row) => setParams({ tab: "insights", video: row.id })}
            />
          )}

          {tab === "insights" && (counts.comment_count ?? 0) === 0 && (
            <WorkflowGate
              title="Collect comments first"
              body="Insights labels comments on a video. Use Collect to pull comment threads, then open Insights."
              href={channelId ? `/intelligence/audience?channel=${encodeURIComponent(channelId)}&tab=collect` : "/intelligence/audience"}
              cta="Go to Collect"
            />
          )}

          {tab === "insights" && (counts.comment_count ?? 0) > 0 && (
            <InsightsTab
              collectedVideos={collectedVideos}
              openVideo={openVideo}
              comments={comments}
              classifySummary={classifySummary}
              commentFilter={commentFilter}
              visibleComments={visibleComments}
              onSelectVideo={(id) => setParams({ tab: "insights", video: id })}
              onFilter={setCommentFilter}
            />
          )}

          {tab === "demand" && (counts.comment_count ?? 0) === 0 && (
            <WorkflowGate
              title="Collect & classify comments first"
              body="Demand clusters recurring asks from labeled comments. Collect threads on Collect, run Classify, then build Demand."
              href={channelId ? `/intelligence/audience?channel=${encodeURIComponent(channelId)}&tab=collect` : "/intelligence/audience"}
              cta="Go to Collect"
            />
          )}

          {tab === "demand" && (counts.comment_count ?? 0) > 0 && (
            <DemandTab
              board={demandBoard}
              detail={demandDetail}
              family={demandFamily}
              clusterId={clusterId}
              busy={demandBusy || watching}
              msg={msg}
              onFamily={(next) => {
                setDemandFamily(next);
                setParams({ tab: "demand", cluster: null });
              }}
              onSelectCluster={(id) => setParams({ tab: "demand", cluster: id })}
              onBuild={buildDemand}
              onOpenInsights={(video) => setParams({ tab: "insights", video, cluster: null })}
            />
          )}
        </>
      )}
    </div>
  );
}

function CollectTab({
  counts,
  status,
  classifyFilter,
  classifyCounts,
  tableVideos,
  selected,
  setSelected,
  jobs,
  msg,
  watching,
  refreshing,
  onStatus,
  onClassifyFilter,
  onTick,
  onFetch,
  onClassify,
  onRefresh,
  onClear,
  onOpen,
}: {
  counts: CommentCoverage | CommentChannelSummary;
  status: string;
  classifyFilter: ClassifyFilter;
  classifyCounts: { all: number; unclassified: number; classified: number };
  tableVideos: CommentVideoRow[];
  selected: Set<string>;
  setSelected: (next: Set<string>) => void;
  jobs: TranscriptJob[];
  msg: string | null;
  watching: boolean;
  refreshing: boolean;
  onStatus: (key: string) => void;
  onClassifyFilter: (key: ClassifyFilter) => void;
  onTick: (n: number) => void;
  onFetch: () => void;
  onClassify: () => void;
  onRefresh: () => void;
  onClear: () => void;
  onOpen: (row: CommentVideoRow) => void;
}) {
  const classifyChips: { key: ClassifyFilter; label: string; n: number }[] = [
    { key: "", label: "All", n: classifyCounts.all },
    { key: "unclassified", label: "Unclassified", n: classifyCounts.unclassified },
    { key: "classified", label: "Classified", n: classifyCounts.classified },
  ];
  return (
    <>
      <section className="flex flex-wrap gap-2">
        {BUCKETS.map((b) => {
          const n = Number(counts[b.coverageKey] ?? 0);
          const on = status === b.key;
          return (
            <button
              key={b.key || "all"}
              type="button"
              onClick={() => onStatus(b.key)}
              className={`border px-3 py-1.5 text-sm ${
                on ? "border-amber text-amber" : "border-line hover:border-amber"
              }`}
            >
              {b.label} <span className="font-mono text-xs text-mute">{fmtInt(n)}</span>
            </button>
          );
        })}
      </section>

      <section className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[10px] uppercase tracking-wider text-mute">Classify</span>
        {classifyChips.map((b) => {
          const on = classifyFilter === b.key;
          return (
            <button
              key={b.key || "classify-all"}
              type="button"
              onClick={() => onClassifyFilter(b.key)}
              className={`border px-3 py-1.5 text-sm ${
                on ? "border-amber text-amber" : "border-line hover:border-amber"
              }`}
            >
              {b.label} <span className="font-mono text-xs text-mute">{fmtInt(b.n)}</span>
            </button>
          );
        })}
      </section>

      <section className="flex flex-wrap items-center gap-2">
        {TICK_COUNTS.map((n) => (
          <button
            key={n}
            type="button"
            className="border border-line px-3 py-1.5 text-sm hover:border-amber"
            onClick={() => onTick(n)}
          >
            {n}
          </button>
        ))}
        <button
          className="bg-amber px-3 py-1.5 text-sm font-medium text-solid hover:opacity-90 disabled:opacity-40"
          disabled={selected.size === 0}
          onClick={onFetch}
        >
          {selected.size === 0 ? "Fetch comments" : `Fetch comments (${selected.size} selected)`}
        </button>
        <button
          className="border border-amber px-3 py-1.5 text-sm text-amber hover:bg-amber/10 disabled:opacity-40"
          disabled={selected.size === 0}
          onClick={onClassify}
        >
          {selected.size === 0 ? "Classify" : `Classify (${selected.size} selected)`}
        </button>
        {selected.size > 0 && (
          <button
            type="button"
            className="border border-line px-3 py-1.5 text-sm hover:border-amber"
            onClick={() => setSelected(new Set())}
          >
            Clear ticks
          </button>
        )}
        <button
          className="border border-line px-3 py-1.5 text-sm hover:border-amber disabled:opacity-40"
          disabled={refreshing}
          onClick={onRefresh}
        >
          {refreshing
            ? "Refreshing counts…"
            : selected.size
              ? `Refresh YouTube counts (${selected.size})`
              : "Refresh YouTube counts"}
        </button>
      </section>
      {msg && <p className="font-mono text-xs text-mute">{msg}</p>}
      {watching && <p className="font-mono text-xs text-amber">Jobs running — polling coverage…</p>}

      <div className="border border-line">
        <div className="max-h-[min(62vh,36rem)] overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 z-10 font-mono text-[11px] uppercase tracking-wider text-mute">
              <tr>
                <th className="bg-ink px-3 py-2">
                  <input
                    type="checkbox"
                    checked={tableVideos.length > 0 && tableVideos.every((v) => selected.has(v.id))}
                    onChange={(e) => {
                      if (e.target.checked) setSelected(new Set(tableVideos.map((v) => v.id)));
                      else setSelected(new Set());
                    }}
                  />
                </th>
                <th className="bg-ink px-3 py-2">Video</th>
                <th className="bg-ink px-3 py-2">Published</th>
                <th className="bg-ink px-3 py-2">Rel</th>
                <th className="bg-ink px-3 py-2">YT comments</th>
                <th className="bg-ink px-3 py-2">Stored</th>
                <th className="bg-ink px-3 py-2">Classified</th>
                <th className="bg-ink px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {tableVideos.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-3 py-8 text-center text-mute">
                    No videos in this filter.
                  </td>
                </tr>
              )}
              {tableVideos.map((v) => (
                <tr
                  key={v.id}
                  className={`border-t border-line align-top ${
                    selected.has(v.id) ? "bg-amber/10" : "hover:bg-white/5"
                  }`}
                >
                  <td className="px-3 py-3">
                    <input
                      type="checkbox"
                      checked={selected.has(v.id)}
                      onChange={(e) => {
                        const next = new Set(selected);
                        if (e.target.checked) next.add(v.id);
                        else next.delete(v.id);
                        setSelected(next);
                      }}
                    />
                  </td>
                  <td className="px-3 py-3">
                    <button
                      type="button"
                      className="text-left font-medium hover:text-amber"
                      onClick={() => onOpen(v)}
                    >
                      {v.title}
                    </button>
                  </td>
                  <td className="px-3 py-3 font-mono text-xs">{fmtDate(v.published_at)}</td>
                  <td className="px-3 py-3 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                  <td className="px-3 py-3 font-mono text-xs">
                    <div>{fmtInt(v.comment_count)}</div>
                    <div className="text-[10px] text-mute">
                      {v.stats_collected_at ? `as of ${fmtDate(v.stats_collected_at)}` : "not yet"}
                    </div>
                  </td>
                  <td className="px-3 py-3 font-mono text-xs">
                    {fmtInt(v.collected_top_level)} + {fmtInt(v.collected_replies)}
                  </td>
                  <td className="px-3 py-3 font-mono text-xs">{fmtInt(v.classified_count)}</td>
                  <td className={`px-3 py-3 font-mono text-xs ${qualityClass(v.status)}`}>{v.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <section className="border border-line">
        <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
          <h3 className="text-sm font-medium">Job queue</h3>
          <button
            type="button"
            className="border border-line px-2 py-1 text-xs hover:border-amber disabled:opacity-40"
            disabled={!jobs.some((j) => j.status === "completed" || j.status === "failed")}
            onClick={onClear}
          >
            Clear
          </button>
        </div>
        <ul className="max-h-48 divide-y divide-line overflow-y-auto">
          {jobs.length === 0 && <li className="px-3 py-3 text-xs text-mute">No comment jobs yet.</li>}
          {sortJobsForQueue(jobs).map((j) => (
            <li key={j.id} className="px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className={`font-mono text-[11px] ${qualityClass(j.status)}`}>
                  {j.job_type === "classify_comments"
                    ? "classify"
                    : j.job_type === "cluster_comments"
                      ? "demand"
                      : "fetch"}{" "}
                  · {j.status}
                </span>
                <span className="font-mono text-[10px] text-mute">
                  {j.job_type === "classify_comments"
                    ? classifyJobLine(j)
                    : j.job_type === "cluster_comments"
                      ? `${fmtInt(j.item_count)} embedded · ${fmtInt(j.skipped_count)} hash-skip`
                      : `${fmtInt(j.item_count)} items`}
                </span>
              </div>
              <p className="mt-1 line-clamp-1 text-xs text-paper/80">{j.video_title || j.input_ref}</p>
              {jobTokenLine(j) && <p className="mt-1 font-mono text-[10px] text-mute">{jobTokenLine(j)}</p>}
              {j.error && <p className="mt-1 text-[11px] text-rust">{j.error}</p>}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function InsightsTab({
  collectedVideos,
  openVideo,
  comments,
  classifySummary,
  commentFilter,
  visibleComments,
  onSelectVideo,
  onFilter,
}: {
  collectedVideos: CommentVideoRow[];
  openVideo: CommentVideoRow | null;
  comments: CommentOut[];
  classifySummary: CommentClassifySummary | null;
  commentFilter: CommentFilter;
  visibleComments: CommentOut[];
  onSelectVideo: (id: string) => void;
  onFilter: (filter: CommentFilter) => void;
}) {
  if (collectedVideos.length === 0) {
    return <p className="text-sm text-mute">Collect comments first, then read labels here.</p>;
  }

  return (
    <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,260px)_minmax(0,1fr)]">
      <aside className="min-w-0 max-h-[min(72vh,44rem)] overflow-y-auto border border-line">
        {collectedVideos.map((v) => {
          const on = openVideo?.id === v.id;
          return (
            <button
              key={v.id}
              type="button"
              onClick={() => onSelectVideo(v.id)}
              className={`block w-full border-b border-line px-3 py-3 text-left last:border-b-0 ${
                on ? "border-l-2 border-l-amber bg-amber/10" : "hover:bg-white/5"
              }`}
            >
              <div className="text-sm font-medium">{v.title}</div>
              <p className="mt-1 font-mono text-[10px] text-mute">
                {fmtInt(v.classified_count)} classified · {fmtDate(v.published_at)}
                {v.relative_performance != null ? ` · ${fmtRatio(v.relative_performance)}` : ""}
              </p>
            </button>
          );
        })}
      </aside>

      <section className="flex min-h-0 flex-col">
        <h3 className="text-lg font-medium">{openVideo ? openVideo.title : "Comments"}</h3>
        {openVideo && classifySummary && (
          <div className="mt-3 space-y-2">
            <p className="font-mono text-[11px] text-mute">
              {fmtInt(classifySummary.classified)} classified of {fmtInt(classifySummary.stored)} stored ·{" "}
              {fmtInt(classifySummary.labeled)} labeled · {fmtInt(classifySummary.none)} none ·{" "}
              {fmtInt(classifySummary.not_sent)} not sent
            </p>
            {(classifySummary.input_tokens || classifySummary.output_tokens || Object.keys(classifySummary.skip_reasons).length > 0) && (
              <p className="font-mono text-[10px] text-mute">
                {Object.keys(classifySummary.skip_reasons).length > 0 && (
                  <>
                    Dropped:{" "}
                    {Object.entries(classifySummary.skip_reasons)
                      .map(([reason, n]) => `${SKIP_COPY[reason] || reason} ${fmtInt(n)}`)
                      .join(" · ")}
                    {(classifySummary.input_tokens || classifySummary.output_tokens) ? " · " : ""}
                  </>
                )}
                {(classifySummary.input_tokens || classifySummary.output_tokens) && (
                  <>
                    {fmtInt(classifySummary.input_tokens || 0)} in · {fmtInt(classifySummary.output_tokens || 0)} out
                    {classifySummary.model ? ` · ${classifySummary.model}` : ""}
                  </>
                )}
              </p>
            )}
            <div className="flex flex-wrap gap-1">
              {(
                [
                  ["all", "All", classifySummary.stored],
                  ["labeled", "Labeled", classifySummary.labeled],
                  ["none", "None", classifySummary.none],
                  ["not_sent", "Not sent", classifySummary.not_sent],
                ] as const
              ).map(([key, label, n]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => onFilter(key)}
                  className={`border px-2 py-0.5 font-mono text-[10px] ${
                    commentFilter === key ? "border-amber text-amber" : "border-line text-mute hover:border-amber"
                  }`}
                >
                  {label} {fmtInt(n)}
                </button>
              ))}
            </div>
            {Object.keys(classifySummary.labels).length > 0 && (
              <div className="flex flex-wrap gap-1">
                {Object.entries(classifySummary.labels)
                  .sort((a, b) => b[1] - a[1])
                  .map(([lab, n]) => {
                    const key = `label:${lab}` as CommentFilter;
                    return (
                      <button
                        key={lab}
                        type="button"
                        onClick={() => onFilter(key)}
                        className={`border px-2 py-0.5 font-mono text-[10px] ${
                          commentFilter === key ? "border-amber text-amber" : "border-line text-mute hover:border-amber"
                        }`}
                      >
                        {LABEL_COPY[lab] || lab} {fmtInt(n)}
                      </button>
                    );
                  })}
              </div>
            )}
          </div>
        )}
        <ul className="mt-4 max-h-[min(58vh,34rem)] space-y-4 overflow-y-auto border-t border-line pt-4">
          {!openVideo && <li className="text-xs text-mute">Pick a collected video.</li>}
          {openVideo && comments.length === 0 && (
            <li className="text-xs text-mute">No comments stored yet for this video.</li>
          )}
          {openVideo && comments.length > 0 && visibleComments.length === 0 && (
            <li className="text-xs text-mute">No comments in this filter.</li>
          )}
          {visibleComments.map((c) => (
            <li key={c.id} className={`border-t border-line pt-3 first:border-t-0 first:pt-0 ${c.is_reply ? "pl-3" : ""}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm text-paper/80">{c.author_display_name || "Unknown"}</span>
                <span className="font-mono text-[10px] text-mute">{fmtInt(c.like_count)} likes</span>
              </div>
              <p className="mt-1 flex flex-wrap gap-1">
                {c.classify_state === "labeled" &&
                  (c.labels || []).map((lab) => (
                    <span key={lab} className="border border-amber px-1.5 py-0.5 font-mono text-[10px] text-amber">
                      {LABEL_COPY[lab] || lab}
                    </span>
                  ))}
                {c.classify_state === "none" && (
                  <span className="border border-line px-1.5 py-0.5 font-mono text-[10px] text-mute">none</span>
                )}
                {c.classify_state === "not_sent" && (
                  <span className="border border-line px-1.5 py-0.5 font-mono text-[10px] text-mute">
                    not sent · {SKIP_COPY[c.skip_reason || ""] || c.skip_reason}
                  </span>
                )}
              </p>
              {c.topic ? <p className="mt-1 text-[11px] text-mute">topic: {c.topic}</p> : null}
              {c.question ? <p className="mt-1 text-sm text-paper/90">{c.question}</p> : null}
              {c.missing_info ? <p className="mt-1 text-[11px] text-mute">missing: {c.missing_info}</p> : null}
              <p className="mt-2 whitespace-pre-wrap text-sm">{c.text_raw}</p>
              <p className="mt-1 font-mono text-[10px] text-mute">{fmtDate(c.published_at)}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function DemandTab({
  board,
  detail,
  family,
  clusterId,
  busy,
  msg,
  onFamily,
  onSelectCluster,
  onBuild,
  onOpenInsights,
}: {
  board: DemandBoard | null;
  detail: DemandClusterDetail | null;
  family: DemandFamily;
  clusterId: string;
  busy: boolean;
  msg: string | null;
  onFamily: (family: DemandFamily) => void;
  onSelectCluster: (id: string) => void;
  onBuild: () => void;
  onOpenInsights: (videoId: string) => void;
}) {
  const families = (["request", "question", "missing", "pushback"] as const).map((key) => ({
    key,
    n: board?.families?.[key] ?? 0,
  }));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="font-mono text-[11px] text-mute">
          Demand score ranks named topics by unique people, videos, and likes.
          Upload-please and well-wishes are omitted. Pushback is not mixed into the score.
          {board?.model ? ` · ${board.model}` : ""}
          {board?.built_at ? ` · built ${fmtDate(board.built_at)}` : ""}
        </p>
        <button
          type="button"
          disabled={busy}
          onClick={onBuild}
          className="bg-amber px-3 py-1.5 text-sm text-solid disabled:opacity-50"
        >
          {busy ? "Building…" : "Build demand"}
        </button>
      </div>
      {msg && <p className="text-sm text-mute">{msg}</p>}
      <div className="flex flex-wrap gap-1">
        {families.map(({ key, n }) => (
          <button
            key={key}
            type="button"
            onClick={() => onFamily(key)}
            className={`border px-2 py-0.5 font-mono text-[10px] ${
              family === key ? "border-amber text-amber" : "border-line text-mute hover:border-amber"
            }`}
          >
            {FAMILY_COPY[key]} {fmtInt(n)}
          </button>
        ))}
      </div>

      <div className="grid h-[calc(100dvh-21rem)] min-h-[28rem] grid-rows-[minmax(0,1fr)_minmax(0,1.15fr)] overflow-hidden border border-line">
        <div className="min-h-0 overflow-y-auto overscroll-contain border-b border-line">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-ink font-mono text-[10px] uppercase tracking-wider text-mute">
              <tr>
                <th className="px-3 py-2 font-normal">Cluster</th>
                <th className="px-3 py-2 font-normal">Family</th>
                <th className="px-3 py-2 font-normal">Comments</th>
                <th className="px-3 py-2 font-normal">Videos</th>
                <th className="px-3 py-2 font-normal">Likes</th>
                <th className="px-3 py-2 font-normal">Score</th>
              </tr>
            </thead>
            <tbody>
              {(board?.clusters || []).map((row) => {
                const on = row.id === clusterId;
                return (
                  <tr
                    key={row.id}
                    onClick={() => onSelectCluster(row.id)}
                    className={`cursor-pointer border-t border-line ${on ? "bg-amber/10" : "hover:bg-white/5"}`}
                  >
                    <td className={`px-3 py-2 ${on ? "border-l-2 border-l-amber" : ""}`}>{row.title}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-mute">{row.family}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{fmtInt(row.comment_count)}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{fmtInt(row.video_count)}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{fmtInt(row.like_sum)}</td>
                    <td className="px-3 py-2 font-mono text-[11px] text-amber">{Math.round(row.score)}</td>
                  </tr>
                );
              })}
              {(!board || board.clusters.length === 0) && (
                <tr>
                  <td colSpan={6} className="px-3 py-8 text-sm text-mute">
                    Classify comments, then Build demand. Clusters are channel-wide, not per video.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="grid min-h-0 overflow-hidden lg:grid-cols-[240px_minmax(0,1fr)]">
          <aside className="min-h-0 overflow-y-auto overscroll-contain border-b border-line p-3 lg:border-b-0 lg:border-r">
            <p className="font-mono text-[10px] uppercase tracking-wider text-mute">Related wordings</p>
            <ul className="mt-2 space-y-2">
              {(detail?.wordings || []).map((w) => (
                <li key={w} className="text-xs text-paper/80">
                  {w}
                </li>
              ))}
              {detail && detail.wordings.length === 0 && (
                <li className="text-xs text-mute">Select a cluster.</li>
              )}
            </ul>
          </aside>
          <section className="flex min-h-0 flex-col overflow-hidden p-3">
            <div className="flex shrink-0 flex-wrap items-baseline justify-between gap-2">
              <div>
                <h3 className="text-sm font-medium">{detail?.cluster.title || "Evidence"}</h3>
                {detail && (
                  <p className="mt-0.5 font-mono text-[10px] text-mute">
                    {fmtInt(detail.cluster.comment_count)} comments · {fmtInt(detail.cluster.video_count)} videos
                  </p>
                )}
              </div>
              {detail?.comments.find((c) => c.video_id) && (
                <button
                  type="button"
                  className="text-sm text-amber underline underline-offset-2 hover:text-paper"
                  onClick={() => {
                    const videoId = detail.comments.find((c) => c.video_id)?.video_id;
                    if (videoId) onOpenInsights(videoId);
                  }}
                >
                  Open in Insights
                </button>
              )}
            </div>
            <ul className="mt-3 min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain">
              {(detail?.comments || []).map((c) => (
                <li key={c.id} className={`border-t border-line pt-3 first:border-t-0 first:pt-0 ${c.is_reply ? "pl-3" : ""}`}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm text-paper/80">{c.author_display_name || "Unknown"}</span>
                    <span className="font-mono text-[10px] text-mute">{fmtInt(c.like_count)} likes</span>
                  </div>
                  <p className="mt-1 flex flex-wrap gap-1">
                    {(c.labels || []).map((lab) => (
                      <span key={lab} className="border border-amber px-1.5 py-0.5 font-mono text-[10px] text-amber">
                        {LABEL_COPY[lab] || lab}
                      </span>
                    ))}
                  </p>
                  {c.question ? <p className="mt-1 text-sm text-paper/90">{c.question}</p> : null}
                  {c.topic ? <p className="mt-1 text-[11px] text-mute">topic: {c.topic}</p> : null}
                  <p className="mt-2 whitespace-pre-wrap text-sm">{c.text_raw}</p>
                  <p className="mt-1 font-mono text-[10px] text-mute">
                    {fmtDate(c.published_at)}
                    {c.video_title ? ` · ${c.video_title}` : ""}
                  </p>
                </li>
              ))}
              {!detail && <li className="text-xs text-mute">Select a cluster to read the original comments.</li>}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
}
