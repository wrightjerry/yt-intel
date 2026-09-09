"use client";

import { useEffect, useState } from "react";
import { api, type ChannelListItem, type Job } from "@/lib/api";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { fmtDate, fmtInt } from "@/lib/format";

function ingestSummary(job: Job): string {
  const progress = job.progress || {};
  const stage = String(progress.stage || "");
  if (job.status === "completed") {
    return `Stored ${fmtInt(job.item_count)} video${job.item_count === 1 ? "" : "s"}. Open the channel to see long-form performance.`;
  }
  if (job.status === "partially_completed") {
    return `Stored ${fmtInt(job.item_count)} videos. Some uploads could not be fetched.`;
  }
  if (job.status === "failed") {
    return "Ingest stopped. Fix the error below and try again.";
  }
  if (stage === "queued") return "Queued…";
  if (stage === "enumerate_uploads") return "Enumerating the uploads playlist…";
  if (stage === "videos.list") return "Fetching public video statistics…";
  if (stage === "metrics") return "Scoring videos against the channel median…";
  return "Working…";
}

export default function HomePage() {
  const [channels, setChannels] = useState<ChannelListItem[]>([]);
  const [input, setInput] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quota, setQuota] = useState<{ used_units: number; remaining_estimate: number; daily_budget: number } | null>(null);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    try {
      const [list, q] = await Promise.all([api.channels(), api.quota()]);
      setChannels(list);
      setQuota(q);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  useEffect(() => {
    if (!job || ["completed", "failed", "partially_completed"].includes(job.status)) {
      return;
    }
    const t = setInterval(async () => {
      const next = await api.job(job.id);
      setJob(next);
      if (["completed", "failed", "partially_completed"].includes(next.status)) {
        refresh();
      }
    }, 1500);
    return () => clearInterval(t);
  }, [job]);

  async function onAdd(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const created = await api.addChannel(input);
      setJob(created);
      setInput("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to enqueue");
    } finally {
      setBusy(false);
    }
  }

  const ingesting = job && !["completed", "failed", "partially_completed"].includes(job.status);

  return (
    <div className="space-y-10">
      <section className="flex flex-col gap-2">
        <h1 className="text-3xl font-medium tracking-tight">Competitors</h1>
        <p className="max-w-2xl text-sm text-mute">
          Paste an <span className="font-mono text-paper">@handle</span> or a{" "}
          <span className="font-mono text-paper">UC…</span> channel ID (not a URL). The engine
          enumerates the official uploads playlist, stores current public statistics, and scores
          each video against that channel&apos;s own long-form median — not subscriber ratio.
        </p>
      </section>

      <form onSubmit={onAdd} className="flex flex-col gap-3 rounded-lg border border-line bg-black/30 p-4 md:flex-row md:items-end">
        <label className="flex-1 text-xs text-mute">
          Add channel
          <input
            className="mt-1 w-full border border-line bg-ink px-3 py-2 font-mono text-sm text-paper outline-none focus:border-amber"
            placeholder="@handle  ·  UCxxxxxxxxxxxxxxxxxxxxxx"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            required
          />
        </label>
        <button
          type="submit"
          disabled={busy || Boolean(ingesting)}
          className="bg-amber px-4 py-2 text-sm font-medium text-ink disabled:opacity-50"
        >
          {busy || ingesting ? "Ingesting…" : "Ingest"}
        </button>
      </form>

      {quota && (
        <p className="font-mono text-xs text-mute">
          YouTube quota (today, resets midnight Pacific): {fmtInt(quota.used_units)} used ·{" "}
          {fmtInt(quota.remaining_estimate)} remaining of {fmtInt(quota.daily_budget)}
        </p>
      )}

      {job && (
        <div className="border border-line p-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-xs uppercase tracking-wider text-mute">
              {job.status === "completed"
                ? "Ingest complete"
                : job.status === "partially_completed"
                  ? "Ingest partially complete"
                  : job.status === "failed"
                    ? "Ingest failed"
                    : "Ingesting"}
            </span>
            <span className="font-mono text-xs text-mute">
              {fmtInt(job.item_count)} stored
              {job.skipped_count ? ` · ${fmtInt(job.skipped_count)} skipped` : ""}
            </span>
          </div>
          <p className="mt-2 text-sm text-paper/80">{ingestSummary(job)}</p>
          {job.status === "completed" && job.channel_id && (
            <a href={`/channels/${job.channel_id}`} className="mt-2 inline-block text-sm text-amber hover:underline">
              Open channel
            </a>
          )}
          {job.error && <p className="mt-2 text-rust">{job.error}</p>}
        </div>
      )}

      {error && <p className="text-sm text-rust">{error}</p>}

      <div className="overflow-x-auto border border-line">
        <table className="w-full text-left text-sm">
          <thead className="bg-black/40 font-mono text-[11px] uppercase tracking-wider text-mute">
            <tr>
              <th className="px-3 py-2">Channel</th>
              <th className="px-3 py-2">
                Subscribers <span className="badge-fact">fact</span>
              </th>
              <th className="px-3 py-2">
                Channel views <span className="badge-fact">fact</span>
              </th>
              <th className="px-3 py-2">Uploads (API)</th>
              <th className="px-3 py-2">Stored</th>
              <th className="px-3 py-2">Last ingest</th>
              <th className="px-3 py-2">Status</th>
            </tr>
          </thead>
          <tbody>
            {channels.length === 0 && (
              <tr>
                <td colSpan={7} className="px-3 py-8 text-center text-mute">
                  No channels yet. Add one above.
                </td>
              </tr>
            )}
            {channels.map((c) => (
              <tr key={c.id} className="border-t border-line hover:bg-white/5">
                <td className="px-3 py-3">
                  <a href={`/channels/${c.id}`} className="flex items-center gap-3">
                    <ChannelAvatar src={c.thumbnail_url} title={c.title} size={36} />
                    <div>
                      <div className="font-medium">{c.title}</div>
                      <div className="font-mono text-[11px] text-mute">{c.youtube_channel_id}</div>
                    </div>
                  </a>
                </td>
                <td className="px-3 py-3 font-mono">
                  {c.hidden_subscriber_count ? "unavailable" : fmtInt(c.subscriber_count)}
                </td>
                <td className="px-3 py-3 font-mono">{fmtInt(c.view_count)}</td>
                <td className="px-3 py-3 font-mono">{fmtInt(c.video_count)}</td>
                <td className="px-3 py-3 font-mono">{fmtInt(c.ingested_video_count)}</td>
                <td className="px-3 py-3 font-mono text-xs">{fmtDate(c.last_ingested_at)}</td>
                <td className="px-3 py-3 font-mono text-xs">{c.latest_job_status ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
