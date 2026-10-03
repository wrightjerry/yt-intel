"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  type TranscriptChannelSummary,
  type TranscriptCoverage,
  type TranscriptJob,
  type TranscriptUsage,
  type VideoRow,
} from "@/lib/api";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { ChannelSelect, PageHero } from "@/components/PageHero";
import { WorkflowGate } from "@/components/WorkflowGate";
import { fmtDate, fmtDuration, fmtInt, fmtRatio, fmtUsd, qualityClass } from "@/lib/format";

type CoverageChipKey = keyof TranscriptCoverage & keyof TranscriptChannelSummary;

const BUCKETS: { key: string; label: string; coverageKey: CoverageChipKey }[] = [
  { key: "", label: "All long-form", coverageKey: "longform_count" },
  { key: "missing", label: "Missing", coverageKey: "missing" },
  { key: "pending", label: "In progress", coverageKey: "pending" },
  { key: "complete", label: "Complete", coverageKey: "complete" },
  { key: "excellent", label: "Excellent", coverageKey: "excellent" },
  { key: "good", label: "Good", coverageKey: "good" },
  { key: "usable", label: "Usable", coverageKey: "usable" },
  { key: "poor", label: "Poor", coverageKey: "poor" },
  { key: "failed", label: "Failed", coverageKey: "failed" },
  { key: "unavailable", label: "Unavailable", coverageKey: "unavailable" },
];

const FETCH_COUNTS = [10, 20, 50];

const FETCH_PICKS: { value: "latest" | "oldest" | "relevance"; label: string }[] = [
  { value: "latest", label: "Latest uploads" },
  { value: "oldest", label: "Oldest uploads" },
  { value: "relevance", label: "Highest relative performance" },
];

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

function publishedMs(iso: string | null): number {
  if (!iso) return 0;
  return new Date(iso).getTime();
}

function isMissingCandidate(v: VideoRow): boolean {
  const job = v.transcript_job_status;
  if (job && ["pending", "running", "retrying"].includes(job)) return false;
  const bucket = v.transcript_bucket ?? v.transcript_quality ?? "missing";
  return bucket === "missing";
}

function sortVideos(items: VideoRow[], pick: "latest" | "oldest" | "relevance"): VideoRow[] {
  const next = [...items];
  if (pick === "oldest") {
    next.sort((a, b) => publishedMs(a.published_at) - publishedMs(b.published_at));
  } else if (pick === "relevance") {
    next.sort((a, b) => (b.relative_performance ?? -1) - (a.relative_performance ?? -1));
  } else {
    next.sort((a, b) => publishedMs(b.published_at) - publishedMs(a.published_at));
  }
  return next;
}

function listSort(pick: "latest" | "oldest" | "relevance"): { sort: string; order: "asc" | "desc" } {
  if (pick === "oldest") return { sort: "published_at", order: "asc" };
  if (pick === "relevance") return { sort: "relative_performance", order: "desc" };
  return { sort: "published_at", order: "desc" };
}

function idsForBatch(
  items: VideoRow[],
  limit: number,
  pick: "latest" | "oldest" | "relevance"
): Set<string> {
  const ids = new Set<string>();
  for (const v of sortVideos(items, pick)) {
    if (ids.size >= limit) break;
    if (isMissingCandidate(v)) ids.add(v.id);
  }
  return ids;
}

export default function TranscriptsRoute() {
  return (
    <Suspense fallback={<p className="text-mute">Loading…</p>}>
      <TranscriptsPage />
    </Suspense>
  );
}

function TranscriptsPage() {
  const search = useSearchParams();
  const router = useRouter();
  const channelId = search.get("channel") || "";
  const quality = search.get("quality") || "";

  const [overview, setOverview] = useState<TranscriptChannelSummary[]>([]);
  const [coverage, setCoverage] = useState<TranscriptCoverage | null>(null);
  const [videos, setVideos] = useState<VideoRow[]>([]);
  const [total, setTotal] = useState(0);
  const [jobs, setJobs] = useState<TranscriptJob[]>([]);
  const [usage, setUsage] = useState<TranscriptUsage | null>(null);
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [autoSelect, setAutoSelect] = useState(false);
  const [fetchLimit, setFetchLimit] = useState(50);
  const [fetchPick, setFetchPick] = useState<"latest" | "oldest" | "relevance">("latest");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [watching, setWatching] = useState(false);
  const loadSeq = useRef(0);

  const channel = overview.find((c) => c.id === channelId) ?? null;

  function setParams(next: { channel?: string; quality?: string }) {
    const p = new URLSearchParams();
    const ch = next.channel === undefined ? channelId : next.channel;
    const bucket = next.quality === undefined ? quality : next.quality;
    if (ch) p.set("channel", ch);
    if (bucket) p.set("quality", bucket);
    router.replace(p.toString() ? `/intelligence/transcripts?${p.toString()}` : "/intelligence/transcripts");
  }

  async function loadOverview() {
    setOverview(await api.transcriptsOverview());
  }

  async function loadChannel(id: string) {
    const seq = ++loadSeq.current;
    const { sort, order } = listSort(fetchPick);
    const [cov, vid, jobList, use] = await Promise.all([
      api.transcriptCoverage(id),
      api.videos(id, {
        q,
        is_short: false,
        sort,
        order,
        limit: 500,
        transcript_quality: quality || undefined,
      }),
      api.transcriptJobs(id),
      api.transcriptUsage(id),
    ]);
    if (seq !== loadSeq.current) {
      return { coverage: cov, jobs: jobList, stale: true as const };
    }
    setCoverage(cov);
    setVideos(vid.items);
    setTotal(vid.total);
    setJobs(jobList);
    setUsage(use);
    return { coverage: cov, jobs: jobList, stale: false as const };
  }

  useEffect(() => {
    loadOverview().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  useEffect(() => {
    if (!channelId) {
      setCoverage(null);
      setVideos([]);
      setJobs([]);
      setUsage(null);
      return;
    }
    loadChannel(channelId).catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channelId, quality, q, fetchPick]);

  useEffect(() => {
    setAutoSelect(false);
    setSelected(new Set());
  }, [channelId, quality, q]);

  useEffect(() => {
    if (!watching || !channelId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    async function tick() {
      try {
        const result = await loadChannel(channelId);
        if (cancelled || result.stale) {
          if (!cancelled) timer = setTimeout(tick, 2000);
          return;
        }
        await loadOverview();
        if (cancelled) return;
        const stillOpen = result.jobs.some((j) =>
          ["pending", "running", "retrying"].includes(j.status)
        );
        if (!stillOpen) {
          setWatching(false);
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
  }, [watching, channelId, quality, q, fetchPick]);

  async function enqueue(mode: string, videoIds?: string[]) {
    if (!channelId) return;
    setError(null);
    setMsg(null);
    try {
      const res = await api.fetchTranscripts(channelId, {
        mode,
        video_ids: videoIds,
        // Only "Retry failed" force-refetches. Selected/missing skip good transcripts.
        force: mode === "failed",
        limit: fetchLimit,
        pick: fetchPick,
      });
      setMsg(
        res.enqueued
          ? `Enqueued ${res.enqueued} transcript job${res.enqueued === 1 ? "" : "s"}.`
          : "Nothing to enqueue."
      );
      setWatching(true);
      setSelected(new Set());
      await loadChannel(channelId);
      await loadOverview();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Enqueue failed");
    }
  }

  async function clearSettledJobs() {
    if (!channelId) return;
    setError(null);
    setMsg(null);
    try {
      const res = await api.clearTranscriptJobs(channelId);
      setMsg(
        res.cleared
          ? `Cleared ${res.cleared} settled job${res.cleared === 1 ? "" : "s"}.`
          : "Nothing settled to clear."
      );
      await loadChannel(channelId);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Clear failed");
    }
  }

  const counts = useMemo(() => coverage ?? channel, [coverage, channel]);

  const sortedVideos = useMemo(() => sortVideos(videos, fetchPick), [videos, fetchPick]);

  const nextBatchIds = useMemo(
    () => idsForBatch(videos, fetchLimit, fetchPick),
    [videos, fetchLimit, fetchPick]
  );

  useEffect(() => {
    if (!autoSelect) return;
    setSelected(nextBatchIds);
  }, [autoSelect, nextBatchIds]);

  function chooseCount(n: number) {
    setAutoSelect(true);
    setFetchLimit(n);
    setSelected(idsForBatch(videos, n, fetchPick));
  }

  function choosePick(pick: "latest" | "oldest" | "relevance") {
    setFetchPick(pick);
    if (autoSelect) setSelected(idsForBatch(videos, fetchLimit, pick));
  }

  const jobLine = useMemo(() => {
    const active = jobs.filter((j) => ["pending", "running", "retrying"].includes(j.status));
    const running = active.filter((j) => j.status === "running").length;
    const queued = active.length - running;
    if (active.length === 0) return "0 jobs";
    const parts: string[] = [];
    if (running) parts.push(`${running} running`);
    if (queued) parts.push(`${queued} queued`);
    return parts.join(" · ");
  }, [jobs]);

  return (
    <div className="page-enter space-y-8 sm:space-y-10">
      <PageHero
        title="Transcripts"
        description={
          <>
            Fetch and quality-score long-form transcripts (Apify). Required before Frameworks.
            Independent of Audience and Thumbnails.
          </>
        }
        needs={["Competitors ingest", "Transcripts"]}
      />

      {error && (
        <div className="border border-rust/50 bg-rust/10 px-4 py-3 text-sm" role="alert">
          {error}
        </div>
      )}

      {overview.length === 0 && !error && (
        <WorkflowGate
          title="Ingest a channel first"
          body="Transcripts attach to stored long-form videos. Add a competitor on Competitors, then come back here to fetch."
          href="/intelligence/competitors"
          cta="Go to Competitors"
        />
      )}

      <ChannelSelect
        value={channelId}
        onChange={(id) => setParams({ channel: id, quality: "" })}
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
              onClick={() => setParams({ channel: c.id })}
              className="flex items-start gap-4 border border-line/90 bg-ink/30 p-4 text-left transition hover:border-amber/50 hover:bg-amber/[0.04]"
            >
              <ChannelAvatar src={c.thumbnail_url} title={c.title} size={48} />
              <div className="min-w-0 flex-1">
                <div className="font-medium text-paper">{c.title}</div>
                <p className="mt-1 font-mono text-[11px] text-mute">
                  {c.complete} complete · {c.missing} missing · {c.pending_jobs} jobs
                </p>
                <div className="mt-2 h-1 overflow-hidden bg-line/80">
                  <div className="h-full bg-amber/80" style={{ width: `${Math.min(c.coverage_pct, 100)}%` }} />
                </div>
                <p className="mt-2 font-mono text-xs text-amber">{c.coverage_pct.toFixed(1)}% coverage</p>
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
                {fmtInt(counts.longform_count)} long-form · {fmtInt(counts.complete)} analyzable · {jobLine}
                {usage ? ` · ${fmtUsd(usage.estimated_cost_usd)} Apify` : ""}
              </p>
            </div>
            <div className="text-right">
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-mute">Coverage</p>
              <p className="font-mono text-2xl text-amber">{counts.coverage_pct.toFixed(1)}%</p>
            </div>
          </section>

          <section className="flex flex-wrap gap-2">
            {BUCKETS.map((b) => {
              const n = Number(counts[b.coverageKey] ?? 0);
              const selectedChip = quality === b.key;
              return (
                <button
                  key={b.key || "all"}
                  type="button"
                  onClick={() => setParams({ quality: b.key })}
                  className={`border px-3 py-1.5 text-sm ${
                    selectedChip ? "border-amber text-amber" : "border-line hover:border-amber"
                  }`}
                >
                  {b.label}{" "}
                  <span className={`font-mono text-xs ${qualityClass(b.key || "complete")}`}>{fmtInt(n)}</span>
                </button>
              );
            })}
          </section>

          <section className="space-y-3 border border-line p-4">
            <div>
              <h3 className="text-sm font-medium">Fetch missing transcripts</h3>
              <p className="mt-1 max-w-2xl text-xs text-mute">
                The table starts with nothing ticked. Click 10, 20, or 50 to tick that many missing
                rows in this sort. Latest / oldest / relative performance only reorders the list.
                Fetch selected sends the ticked set (skips videos that already have a good
                transcript). The gold button fetches missing from the engine without needing ticks.
                Retry failed is the only action that force-refetches.
              </p>
            </div>
            <div className="flex flex-wrap items-end gap-4">
              <fieldset>
                <legend className="mb-1 text-xs text-mute">How many</legend>
                <div className="flex gap-1">
                  {FETCH_COUNTS.map((n) => {
                    const on = fetchLimit === n;
                    return (
                      <button
                        key={n}
                        type="button"
                        aria-pressed={on}
                        onClick={() => chooseCount(n)}
                        className={`px-3 py-1.5 text-sm ${
                          on ? "bg-amber font-medium text-solid" : "border border-line text-paper hover:border-amber"
                        }`}
                      >
                        {n}
                      </button>
                    );
                  })}
                </div>
              </fieldset>
              <fieldset>
                <legend className="mb-1 text-xs text-mute">Which missing videos</legend>
                <div className="flex flex-wrap gap-1">
                  {FETCH_PICKS.map((opt) => {
                    const on = fetchPick === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        aria-pressed={on}
                        onClick={() => choosePick(opt.value)}
                        className={`px-3 py-1.5 text-sm ${
                          on ? "bg-amber font-medium text-solid" : "border border-line text-paper hover:border-amber"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </fieldset>
            </div>
            <p className="font-mono text-xs text-amber">
              Next batch: {fetchLimit} missing · {FETCH_PICKS.find((p) => p.value === fetchPick)?.label.toLowerCase()}
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                className="bg-amber px-3 py-1.5 text-sm font-medium text-solid hover:opacity-90"
                onClick={() => enqueue("missing")}
              >
                Fetch {fetchLimit} {FETCH_PICKS.find((p) => p.value === fetchPick)?.label.toLowerCase()}
              </button>
              <button className="border border-line px-3 py-1.5 text-sm hover:border-amber" onClick={() => enqueue("failed")}>
                Retry failed
              </button>
              <button
                className="border border-line px-3 py-1.5 text-sm hover:border-amber disabled:opacity-40"
                disabled={selected.size === 0}
                onClick={() => enqueue("selected", [...selected])}
              >
                Fetch selected ({selected.size})
              </button>
              <label className="ml-auto text-xs text-mute">
                Search titles
                <input
                  className="mt-1 block border border-line bg-ink px-2 py-1 font-mono text-sm"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </label>
            </div>
          </section>
          {msg && <p className="font-mono text-xs text-mute">{msg}</p>}
          {watching && (
            <p className="font-mono text-xs text-amber">Jobs running — polling coverage…</p>
          )}

          <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,280px)]">
            <div className="border border-line">
              <div className="max-h-[min(62vh,36rem)] overflow-auto">
                <table className="w-full text-left text-sm">
                  <thead className="sticky top-0 z-10 font-mono text-[11px] uppercase tracking-wider text-mute">
                    <tr>
                      <th className="bg-ink px-3 py-2">
                        <input
                          type="checkbox"
                          checked={
                            sortedVideos.some(isMissingCandidate) &&
                            sortedVideos.filter(isMissingCandidate).every((v) => selected.has(v.id))
                          }
                          onChange={(e) => {
                            setAutoSelect(false);
                            if (e.target.checked) {
                              setSelected(new Set(sortedVideos.filter(isMissingCandidate).map((v) => v.id)));
                            } else {
                              setSelected(new Set());
                            }
                          }}
                        />
                      </th>
                      <th className="bg-ink px-3 py-2">Video</th>
                      <th className="bg-ink px-3 py-2">Published</th>
                      <th className="bg-ink px-3 py-2">Rel</th>
                      <th className="bg-ink px-3 py-2">Dur</th>
                      <th className="bg-ink px-3 py-2">Quality</th>
                      <th className="bg-ink px-3 py-2">Coverage</th>
                      <th className="bg-ink px-3 py-2">Words</th>
                    </tr>
                  </thead>
                <tbody>
                  {sortedVideos.length === 0 && (
                    <tr>
                      <td colSpan={8} className="px-3 py-8 text-center text-mute">
                        No videos in this bucket.
                      </td>
                    </tr>
                  )}
                  {sortedVideos.map((v) => {
                    const status = v.transcript_job_status ?? v.transcript_bucket ?? v.transcript_quality ?? "missing";
                    const ticked = selected.has(v.id);
                    return (
                      <tr
                        key={v.id}
                        className={`border-t border-line align-top hover:bg-white/5 ${
                          ticked ? "bg-amber/20" : ""
                        }`}
                      >
                        <td className="px-3 py-3">
                          <input
                            type="checkbox"
                            checked={ticked}
                            onChange={(e) => {
                              setAutoSelect(false);
                              const next = new Set(selected);
                              if (e.target.checked) next.add(v.id);
                              else next.delete(v.id);
                              setSelected(next);
                            }}
                          />
                        </td>
                        <td className="px-3 py-3">
                          <a className="font-medium hover:text-amber" href={`/intelligence/videos/${v.id}`}>
                            {v.title}
                          </a>
                        </td>
                        <td className="px-3 py-3 font-mono text-xs">{fmtDate(v.published_at)}</td>
                        <td className="px-3 py-3 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                        <td className="px-3 py-3 font-mono text-xs">{fmtDuration(v.duration_seconds)}</td>
                        <td className={`px-3 py-3 font-mono text-xs ${qualityClass(status)}`}>{status}</td>
                        <td className="px-3 py-3 font-mono text-xs">
                          {v.transcript_coverage != null ? `${Math.round(v.transcript_coverage * 100)}%` : "—"}
                        </td>
                        <td className="px-3 py-3 font-mono text-xs">{fmtInt(v.transcript_word_count)}</td>
                      </tr>
                    );
                  })}
                </tbody>
                </table>
              </div>
              <p className="border-t border-line px-3 py-2 font-mono text-[11px] text-mute">
                {fmtInt(total)} videos in this filter (showing {sortedVideos.length}) · sorted{" "}
                {FETCH_PICKS.find((p) => p.value === fetchPick)?.label.toLowerCase()}
                {selected.size > 0 ? ` · ${selected.size} ticked` : ""}
              </p>
            </div>

            <aside className="flex flex-col gap-4 lg:h-[min(62vh,36rem)]">
              <section className="flex min-h-0 flex-[3] flex-col border border-line">
                <div className="flex shrink-0 items-center justify-between gap-2 px-3 pt-3">
                  <h3 className="text-sm font-medium">Job queue</h3>
                  <button
                    type="button"
                    className="border border-line px-2 py-1 text-xs hover:border-amber disabled:opacity-40"
                    disabled={!jobs.some((j) => j.status === "completed" || j.status === "failed")}
                    onClick={() => void clearSettledJobs()}
                  >
                    Clear
                  </button>
                </div>
                <ul className="mt-3 min-h-0 max-h-56 flex-1 space-y-2 overflow-y-auto px-3 pb-3 lg:max-h-none">
                  {jobs.length === 0 && <li className="text-xs text-mute">No transcript jobs yet.</li>}
                  {sortJobsForQueue(jobs).map((j) => (
                    <li key={j.id} className="border-t border-line pt-2 first:border-t-0 first:pt-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className={`font-mono text-[11px] ${qualityClass(j.status === "completed" ? "excellent" : j.status)}`}>
                          {j.status}
                        </span>
                        <span className="font-mono text-[10px] text-mute">{j.attempts}×</span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs text-paper/80">
                        {j.video_title || j.youtube_video_id || j.input_ref}
                      </p>
                      {j.error && <p className="mt-1 text-[11px] text-rust">{j.error}</p>}
                    </li>
                  ))}
                </ul>
              </section>

              <section className="flex min-h-0 flex-[2] flex-col border border-line">
                <div className="shrink-0 px-3 pt-3">
                  <h3 className="text-sm font-medium">
                    Cost <span className="badge-fact">ledger</span>
                  </h3>
                  {usage ? (
                    <>
                      <p className="mt-2 font-mono text-lg text-amber">{fmtUsd(usage.estimated_cost_usd)}</p>
                      <p className="mt-1 font-mono text-[11px] text-mute">
                        {fmtInt(usage.videos_successful)} ok · {fmtInt(usage.videos_failed)} failed · {fmtInt(usage.run_count)}{" "}
                        runs
                      </p>
                    </>
                  ) : (
                    <p className="mt-2 text-xs text-mute">No provider runs yet.</p>
                  )}
                </div>
                {usage && (
                  <ul className="mt-3 min-h-0 max-h-40 flex-1 space-y-1 overflow-y-auto px-3 pb-3 lg:max-h-none">
                    {usage.runs.map((r) => (
                      <li key={r.id} className="font-mono text-[11px] text-mute">
                        {fmtDate(r.retrieved_at)} · {fmtUsd(r.estimated_cost_usd)} · {r.videos_successful}/{r.videos_requested}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
