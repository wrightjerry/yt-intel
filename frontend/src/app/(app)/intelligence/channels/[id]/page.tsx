"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type ChannelOverview, type Job, type TranscriptJob, type VideoRow } from "@/lib/api";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { bucketClass, bucketLabel, fmtDate, fmtDuration, fmtInt, fmtRatio, qualityClass } from "@/lib/format";

const BUCKETS = [
  "severe_underperformer",
  "underperformer",
  "normal",
  "strong",
  "major_outlier",
  "breakout",
];

const OPEN_JOB = new Set(["pending", "running", "retrying"]);

function sortJobsForQueue(jobs: TranscriptJob[]): TranscriptJob[] {
  return [...jobs].sort((a, b) => {
    const aOpen = OPEN_JOB.has(a.status) ? 0 : 1;
    const bOpen = OPEN_JOB.has(b.status) ? 0 : 1;
    if (aOpen !== bOpen) return aOpen - bOpen;
    const rank: Record<string, number> = { running: 0, retrying: 1, pending: 2 };
    return (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
  });
}

function jobTypeLabel(job: TranscriptJob): string {
  switch (job.job_type) {
    case "ingest_channel":
      return "Refresh stats";
    case "fetch_transcript":
      return "transcript";
    case "analyze_content": {
      const work = (job.progress as { work?: string } | null)?.work;
      return work === "chunks" ? "chunks" : "structure";
    }
    case "fetch_comments":
      return "comments";
    case "classify_comments":
      return "classify";
    case "cluster_comments":
      return "demand";
    default:
      return job.job_type;
  }
}

function jobSubject(job: TranscriptJob): string {
  if (job.job_type === "ingest_channel") {
    return job.channel_title || job.input_ref || "channel";
  }
  return job.video_title || job.channel_title || job.input_ref || "—";
}

function progressHint(job: TranscriptJob): string | null {
  const p = job.progress as { stage?: string; work?: string } | null;
  if (!p) return null;
  if (typeof p.stage === "string" && p.stage) return p.stage;
  if (typeof p.work === "string" && p.work) return p.work;
  return null;
}

export default function ChannelPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [overview, setOverview] = useState<ChannelOverview | null>(null);
  const [videos, setVideos] = useState<VideoRow[]>([]);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [bucket, setBucket] = useState("");
  const [sort, setSort] = useState("published_at");
  const [shorts, setShorts] = useState<"all" | "long" | "short">("long");
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [ingestJobs, setIngestJobs] = useState<TranscriptJob[]>([]);
  const [openJobs, setOpenJobs] = useState<TranscriptJob[]>([]);
  const openIngestRef = useRef<Set<string>>(new Set());

  async function load() {
    try {
      const ov = await api.overview(id);
      setOverview(ov);
      const vid = await api.videos(id, {
        q,
        bucket: bucket || undefined,
        is_short: shorts === "all" ? undefined : shorts === "short",
        sort,
        order: sort === "title" ? "asc" : "desc",
        limit: 500,
      });
      setVideos(vid.items);
      setTotal(vid.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }

  async function loadJobs() {
    const [ingest, open] = await Promise.all([api.ingestJobs(id), api.openJobs()]);
    setIngestJobs(ingest);
    setOpenJobs(open);
    return { ingest, open };
  }

  useEffect(() => {
    load();
    loadJobs().catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, q, bucket, sort, shorts]);

  useEffect(() => {
    if (!job || ["completed", "failed", "partially_completed", "unavailable"].includes(job.status)) return;
    const t = setInterval(async () => {
      const next = await api.job(job.id);
      setJob(next);
      if (["completed", "failed", "partially_completed", "unavailable"].includes(next.status)) load();
    }, 1500);
    return () => clearInterval(t);
  }, [job]);

  const hasOpenJobs = openJobs.length > 0 || ingestJobs.some((j) => OPEN_JOB.has(j.status));

  useEffect(() => {
    openIngestRef.current = new Set(ingestJobs.filter((j) => OPEN_JOB.has(j.status)).map((j) => j.id));
  }, [ingestJobs]);

  useEffect(() => {
    if (!hasOpenJobs) return;
    const t = setInterval(async () => {
      try {
        const prevOpenIngest = openIngestRef.current;
        const { ingest } = await loadJobs();
        const finished = [...prevOpenIngest].some((jid) => {
          const row = ingest.find((j) => j.id === jid);
          return row && !OPEN_JOB.has(row.status);
        });
        if (finished) load();
      } catch {
        /* ignore poll errors */
      }
    }, 1500);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasOpenJobs, id]);

  const queueRows = useMemo(() => {
    const openIds = new Set(openJobs.map((j) => j.id));
    const settledIngest = ingestJobs.filter((j) => !OPEN_JOB.has(j.status) && !openIds.has(j.id));
    return [...sortJobsForQueue(openJobs), ...settledIngest];
  }, [openJobs, ingestJobs]);

  const chart = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const b of BUCKETS) counts[b] = 0;
    for (const v of videos) {
      if (v.performance_bucket) counts[v.performance_bucket] = (counts[v.performance_bucket] || 0) + 1;
    }
    return BUCKETS.map((b) => ({ name: bucketLabel(b), count: counts[b] }));
  }, [videos]);

  async function clearSettled() {
    await api.clearIngestJobs(id);
    await loadJobs();
  }

  if (!overview) {
    return <p className="text-mute">{error ?? "Loading…"}</p>;
  }

  return (
    <div className="min-w-0 space-y-8">
      <a href="/intelligence/competitors" className="font-mono text-xs text-mute hover:text-amber">
        ← Competitors
      </a>

      <section className="flex min-w-0 flex-col gap-6 md:flex-row md:items-start">
        <ChannelAvatar src={overview.thumbnail_url} title={overview.title} size={96} />
        <div className="min-w-0 flex-1">
          <h1 className="break-words text-3xl font-medium">{overview.title}</h1>
          <p className="mt-1 font-mono text-xs text-mute">{overview.youtube_channel_id}</p>
          <p className="mt-3 max-w-3xl text-sm text-paper/70 line-clamp-3">{overview.description}</p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <button
            className="border border-line px-3 py-2 text-sm hover:border-amber"
            onClick={async () => {
              const j = await api.refresh(id);
              setJob(j);
              await loadJobs();
            }}
          >
            Refresh stats
          </button>
          <p className="max-w-[14rem] text-right font-mono text-[10px] text-mute">
            Channel-wide ingest (not per video)
          </p>
        </div>
      </section>

      {job && (
        <p className="font-mono text-xs text-mute">
          Job {job.status}
          {job.status === "pending" || job.status === "retrying"
            ? " (queued — may wait if the worker is busy with other jobs)"
            : ""}{" "}
          · {job.item_count} stored · {job.skipped_count} skipped
          {job.error ? ` · ${job.error}` : ""}
        </p>
      )}

      <section className="border border-line">
        <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
          <h3 className="text-sm font-medium">Job queue</h3>
          <button
            type="button"
            className="border border-line px-2 py-1 text-xs hover:border-amber disabled:opacity-40"
            disabled={
              !ingestJobs.some(
                (j) => j.status === "completed" || j.status === "failed" || j.status === "partially_completed"
              )
            }
            onClick={clearSettled}
          >
            Clear
          </button>
        </div>
        <ul className="max-h-56 divide-y divide-line overflow-y-auto">
          {queueRows.length === 0 && (
            <li className="px-3 py-3 text-xs text-mute">No open jobs · no recent refresh jobs.</li>
          )}
          {queueRows.map((j) => {
            const hint = progressHint(j);
            return (
              <li key={j.id} className="px-3 py-2">
                <div className="flex items-center justify-between gap-2">
                  <span className={`font-mono text-[11px] ${qualityClass(j.status)}`}>
                    {jobTypeLabel(j)} · {j.status}
                    {OPEN_JOB.has(j.status) && j.job_type !== "ingest_channel" ? " · global" : ""}
                  </span>
                  <span className="font-mono text-[10px] text-mute">
                    {j.job_type === "ingest_channel"
                      ? `${fmtInt(j.item_count)} stored`
                      : hint || `${fmtInt(j.item_count)} items`}
                    {j.skipped_count ? ` · ${fmtInt(j.skipped_count)} skip` : ""}
                  </span>
                </div>
                <p className="mt-1 line-clamp-1 text-xs text-paper/80">
                  {jobSubject(j)}
                  {j.channel_title && j.job_type !== "ingest_channel" ? ` · ${j.channel_title}` : ""}
                </p>
                {j.error && <p className="mt-1 text-[11px] text-rust">{j.error}</p>}
              </li>
            );
          })}
        </ul>
      </section>

      <section className="grid gap-4 md:grid-cols-4">
        <Stat label="Subscribers" value={overview.hidden_subscriber_count ? "unavailable" : fmtInt(overview.subscriber_count)} kind="fact" />
        <Stat label="Channel views" value={fmtInt(overview.view_count)} kind="fact" />
        <Stat label="Median views (long-form)" value={fmtInt(overview.median_views ? Math.round(overview.median_views) : null)} kind="derived" />
        <Stat label="Uploads / week" value={overview.upload_frequency_per_week?.toFixed(2) ?? "—"} kind="derived" />
        <Stat label="Stored videos" value={fmtInt(overview.ingested_video_count)} kind="fact" />
        <Stat label="Long-form / Shorts" value={`${overview.longform_count} / ${overview.shorts_count}`} kind="derived" />
        <Stat label="Mean views" value={fmtInt(overview.mean_views ? Math.round(overview.mean_views) : null)} kind="derived" />
        <Stat label="MAD" value={fmtInt(overview.mad_views ? Math.round(overview.mad_views) : null)} kind="derived" />
      </section>
        <p className="font-mono text-[11px] text-mute">
        Reference group: {overview.reference_group} · calculation {overview.calculation_version ?? "—"} · last ingest{" "}
        {fmtDate(overview.last_ingested_at)}
      </p>

      <section className="flex items-center justify-between gap-4 border border-line p-4">
        <div>
          <h2 className="text-sm font-medium">
            Transcripts <span className="badge-fact">source · Apify</span>
          </h2>
          <p className="mt-1 font-mono text-xs text-mute">
            {fmtInt(overview.transcript_complete ?? 0)} complete · {fmtInt(overview.transcript_missing ?? 0)} missing
            {(overview.transcript_pending ?? 0) > 0 ? ` · ${overview.transcript_pending} in progress` : ""}
            {(overview.transcript_failed ?? 0) > 0 ? ` · ${overview.transcript_failed} failed` : ""}
          </p>
        </div>
        <div className="flex items-center gap-4">
          <span className="font-mono text-lg text-amber">{(overview.transcript_coverage_pct ?? 0).toFixed(1)}%</span>
          <a href={`/intelligence/transcripts?channel=${id}`} className="border border-line px-3 py-1.5 text-sm hover:border-amber">
            Open workspace
          </a>
        </div>
      </section>

      <section className="border border-line p-4">
        <h2 className="mb-3 text-sm font-medium">
          Outlier distribution <span className="badge-derived">derived · all_longform</span>
        </h2>
        <div className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chart}>
              <XAxis dataKey="name" tick={{ fill: "#8a8478", fontSize: 10 }} />
              <YAxis tick={{ fill: "#8a8478", fontSize: 10 }} allowDecimals={false} />
              <Tooltip
                contentStyle={{
                  background: "rgb(var(--surface))",
                  border: "1px solid rgb(var(--line))",
                  color: "rgb(var(--paper))",
                }}
              />
              <Bar dataKey="count" fill="#d4a017" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-mute">
          Search titles
          <input className="mt-1 block border border-line bg-ink px-2 py-1 font-mono text-sm" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label className="text-xs text-mute">
          Bucket
          <select className="mt-1 block border border-line bg-ink px-2 py-1 text-sm" value={bucket} onChange={(e) => setBucket(e.target.value)}>
            <option value="">All</option>
            {BUCKETS.map((b) => (
              <option key={b} value={b}>
                {bucketLabel(b)}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-mute">
          Format
          <select className="mt-1 block border border-line bg-ink px-2 py-1 text-sm" value={shorts} onChange={(e) => setShorts(e.target.value as typeof shorts)}>
            <option value="long">Long-form</option>
            <option value="short">Shorts</option>
            <option value="all">All</option>
          </select>
        </label>
        <label className="text-xs text-mute">
          Sort
          <select className="mt-1 block border border-line bg-ink px-2 py-1 text-sm" value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="published_at">Published</option>
            <option value="view_count">Views</option>
            <option value="relative_performance">Relative performance</option>
            <option value="duration_seconds">Duration</option>
          </select>
        </label>
        <span className="ml-auto font-mono text-xs text-mute">{total} videos</span>
      </section>

      <div className="max-h-[min(62vh,36rem)] overflow-auto border border-line">
        <table className="w-full text-left text-sm">
          <thead className="sticky top-0 z-10 font-mono text-[11px] uppercase tracking-wider text-mute">
            <tr>
              <th className="bg-ink px-3 py-2">Video</th>
              <th className="bg-ink px-3 py-2">Published</th>
              <th className="bg-ink px-3 py-2">Dur</th>
              <th className="bg-ink px-3 py-2">
                Views <span className="badge-fact">fact</span>
              </th>
              <th className="bg-ink px-3 py-2">Likes</th>
              <th className="bg-ink px-3 py-2">Age</th>
              <th className="bg-ink px-3 py-2">
                Rel. perf <span className="badge-derived">derived</span>
              </th>
              <th className="bg-ink px-3 py-2">Percentile</th>
              <th className="bg-ink px-3 py-2">Bucket</th>
              <th className="bg-ink px-3 py-2">Transcript</th>
            </tr>
          </thead>
          <tbody>
            {videos.map((v) => (
              <tr key={v.id} className="border-t border-line align-top hover:bg-white/5">
                <td className="px-3 py-3">
                  <div className="flex gap-3">
                    {v.thumbnail_url && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={v.thumbnail_url}
                        alt=""
                        referrerPolicy="no-referrer"
                        className="h-12 w-20 object-cover"
                      />
                    )}
                    <div>
                      <a className="font-medium hover:text-amber" href={`/intelligence/videos/${v.id}`}>
                        {v.title}
                      </a>
                      {v.is_short && <span className="ml-2 font-mono text-[10px] text-mute">SHORT</span>}
                    </div>
                  </div>
                </td>
                <td className="px-3 py-3 font-mono text-xs">{fmtDate(v.published_at)}</td>
                <td className="px-3 py-3 font-mono text-xs">{fmtDuration(v.duration_seconds)}</td>
                <td className="px-3 py-3 font-mono">{fmtInt(v.view_count)}</td>
                <td className="px-3 py-3 font-mono">{fmtInt(v.like_count)}</td>
                <td className="px-3 py-3 font-mono text-xs">{v.age_in_days ?? "—"}d</td>
                <td className={`px-3 py-3 font-mono ${bucketClass(v.performance_bucket)}`}>{fmtRatio(v.relative_performance)}</td>
                <td className="px-3 py-3 font-mono text-xs">
                  {v.percentile_rank !== null && v.percentile_rank !== undefined ? `${v.percentile_rank.toFixed(0)}th` : "—"}
                </td>
                <td className={`px-3 py-3 text-xs ${bucketClass(v.performance_bucket)}`}>{bucketLabel(v.performance_bucket)}</td>
                <td className="px-3 py-3 font-mono text-xs">
                  <a className="hover:text-amber" href={`/intelligence/videos/${v.id}`}>
                    {v.transcript_job_status ?? v.transcript_quality ?? v.transcript_status ?? "missing"}
                  </a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Stat({ label, value, kind }: { label: string; value: string; kind: "fact" | "derived" }) {
  return (
    <div className="border border-line p-3">
      <div className="flex items-center justify-between">
        <span className="text-xs text-mute">{label}</span>
        <span className={kind === "fact" ? "badge-fact" : "badge-derived"}>{kind}</span>
      </div>
      <div className="mt-1 font-mono text-lg">{value}</div>
    </div>
  );
}
