"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  type ChannelListItem,
  type ThumbnailCoverage,
  type ThumbnailVideoRow,
  type TranscriptJob,
} from "@/lib/api";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { fmtInt, fmtRatio } from "@/lib/format";

type Tab = "acquire" | "inspect" | "cohorts";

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

export default function ThumbnailsRoute() {
  return (
    <Suspense fallback={<p className="text-mute">Loading…</p>}>
      <ThumbnailsPage />
    </Suspense>
  );
}

function ThumbnailsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const channelId = params.get("channel") || "";
  const rawTab = params.get("tab") || "acquire";
  const tab: Tab = rawTab === "inspect" || rawTab === "cohorts" ? rawTab : "acquire";

  const [channels, setChannels] = useState<ChannelListItem[]>([]);
  const [coverage, setCoverage] = useState<ThumbnailCoverage | null>(null);
  const [videos, setVideos] = useState<ThumbnailVideoRow[]>([]);
  const [jobs, setJobs] = useState<TranscriptJob[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [watching, setWatching] = useState(false);

  function setParams(next: { channel?: string | null; tab?: Tab | null }) {
    const p = new URLSearchParams();
    const ch = next.channel === undefined ? channelId : next.channel;
    const tb = next.tab === undefined ? tab : next.tab;
    if (ch) p.set("channel", ch);
    if (tb && tb !== "acquire") p.set("tab", tb);
    router.replace(p.toString() ? `/thumbnails?${p.toString()}` : "/thumbnails");
  }

  async function load(id: string) {
    const [cov, vids, j] = await Promise.all([
      api.thumbnailsCoverage(id),
      api.thumbnailsVideos(id),
      api.thumbnailsJobs(id),
    ]);
    setCoverage(cov);
    setVideos(vids);
    setJobs(j);
  }

  useEffect(() => {
    api.channels().then(setChannels).catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!channelId) return;
    setSelected(new Set());
    setMsg(null);
    setError(null);
    load(channelId).catch((e) => setError(String(e)));
  }, [channelId]);

  useEffect(() => {
    if (!channelId || !watching) return;
    const t = setInterval(() => {
      load(channelId)
        .then(() => {
          /* keep watching while open jobs exist */
        })
        .catch(() => undefined);
    }, 2000);
    return () => clearInterval(t);
  }, [channelId, watching]);

  useEffect(() => {
    const open = jobs.some((j) => OPEN_JOB.has(j.status) && j.status !== "failed");
    if (!open && watching) setWatching(false);
  }, [jobs, watching]);

  const queue = useMemo(() => sortJobsForQueue(jobs), [jobs]);

  async function acquireSelected() {
    if (!channelId || selected.size === 0) return;
    setError(null);
    try {
      const res = await api.acquireThumbnails(channelId, {
        mode: "selected",
        video_ids: [...selected],
      });
      setMsg(`Enqueued ${res.enqueued}`);
      setWatching(true);
      await load(channelId);
    } catch (e) {
      setError(String(e));
    }
  }

  async function acquireCohort15() {
    if (!channelId) return;
    setError(null);
    try {
      const res = await api.acquireThumbnails(channelId, { mode: "cohort15" });
      setMsg(`Enqueued ${res.enqueued} (cohort15)`);
      setWatching(true);
      await load(channelId);
    } catch (e) {
      setError(String(e));
    }
  }

  async function clearJobs() {
    if (!channelId) return;
    setError(null);
    try {
      const res = await api.clearThumbnailJobs(channelId);
      setMsg(`Cleared ${res.cleared}`);
      await load(channelId);
    } catch (e) {
      setError(String(e));
    }
  }

  function toggleAllVisible() {
    if (selected.size === videos.length) setSelected(new Set());
    else setSelected(new Set(videos.map((v) => v.id)));
  }

  return (
    <div className="min-w-0 space-y-8">
      <section className="flex min-w-0 flex-col gap-2">
        <h1 className="text-3xl font-medium tracking-tight">Thumbnails</h1>
        <p className="max-w-2xl text-sm text-mute">
          Preserve original packaging, then reverse-engineer visual patterns. Relative performance
          only — not CTR.
        </p>
      </section>

      {error && <p className="text-sm text-rust">{error}</p>}

      <section className="flex flex-wrap gap-2">
        {channels.map((c) => {
          const on = c.id === channelId;
          return (
            <button
              key={c.id}
              type="button"
              onClick={() => setParams({ channel: c.id })}
              className={`flex items-center gap-2 border px-3 py-1.5 text-sm ${
                on ? "border-amber text-amber" : "border-line hover:border-amber"
              }`}
            >
              <ChannelAvatar src={c.thumbnail_url} title={c.title} size={20} />
              {c.title}
            </button>
          );
        })}
      </section>

      {channelId && (
        <>
          <nav className="flex flex-wrap gap-4 border-b border-line pb-2">
            {(
              [
                ["acquire", "Acquire", false],
                ["inspect", "Inspect", true],
                ["cohorts", "Cohorts", true],
              ] as const
            ).map(([key, label, soon]) => (
              <button
                key={key}
                type="button"
                disabled={soon}
                onClick={() => !soon && setParams({ tab: key })}
                className={`font-mono text-xs tracking-wide ${
                  tab === key ? "text-amber" : soon ? "cursor-not-allowed text-mute/50" : "text-mute hover:text-paper"
                }`}
              >
                {label}
                {soon ? <span className="ml-1 text-[10px]">soon</span> : null}
              </button>
            ))}
          </nav>

          {tab === "acquire" && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="font-mono text-[11px] text-mute">
                  {coverage
                    ? `${fmtInt(coverage.eligible)} eligible · ${fmtInt(coverage.stored)} stored · ${fmtInt(
                        coverage.missing
                      )} missing · ${fmtInt(coverage.pending)} pending · ${fmtInt(coverage.failed)} failed`
                    : "Loading coverage…"}
                  {watching ? " · watching jobs…" : ""}
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="bg-amber px-3 py-1.5 text-sm font-medium text-ink disabled:opacity-40"
                    disabled={selected.size === 0}
                    onClick={acquireSelected}
                  >
                    {selected.size === 0 ? "Acquire selected" : `Acquire selected (${selected.size})`}
                  </button>
                  <button
                    type="button"
                    title="Up to 5 breakout/strong + 5 normal + 5 under by relative performance."
                    className="border border-amber px-3 py-1.5 text-sm text-amber hover:bg-amber/10"
                    onClick={acquireCohort15}
                  >
                    Acquire 15 for cohort test
                  </button>
                  <button
                    type="button"
                    className="border border-line px-3 py-1.5 text-sm hover:border-amber"
                    onClick={clearJobs}
                  >
                    Clear settled
                  </button>
                </div>
              </div>
              {msg && <p className="text-sm text-mute">{msg}</p>}

              <div className="max-h-[min(62vh,36rem)] overflow-auto border border-line">
                <table className="w-full min-w-[820px] text-left text-sm">
                  <thead className="sticky top-0 z-10 bg-ink">
                    <tr className="border-b border-line font-mono text-[10px] uppercase tracking-wider text-mute">
                      <th className="bg-ink px-3 py-2">
                        <input
                          type="checkbox"
                          checked={videos.length > 0 && selected.size === videos.length}
                          onChange={toggleAllVisible}
                        />
                      </th>
                      <th className="bg-ink px-3 py-2">Thumb</th>
                      <th className="bg-ink px-3 py-2">Title</th>
                      <th className="bg-ink px-3 py-2">Rel perf</th>
                      <th className="bg-ink px-3 py-2">Bucket</th>
                      <th className="bg-ink px-3 py-2">Status</th>
                      <th className="bg-ink px-3 py-2">Dims</th>
                    </tr>
                  </thead>
                  <tbody>
                    {videos.map((v) => {
                      const checked = selected.has(v.id);
                      const imgSrc = v.asset_id
                        ? api.thumbnailAssetImageUrl(channelId, v.asset_id)
                        : v.thumbnail_url;
                      return (
                        <tr key={v.id} className="border-b border-line/60 align-middle">
                          <td className="px-3 py-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => {
                                const next = new Set(selected);
                                if (checked) next.delete(v.id);
                                else next.add(v.id);
                                setSelected(next);
                              }}
                            />
                          </td>
                          <td className="px-3 py-2">
                            {imgSrc ? (
                              // eslint-disable-next-line @next/next/no-img-element
                              <img
                                src={imgSrc}
                                alt=""
                                referrerPolicy="no-referrer"
                                className="h-12 w-20 object-cover"
                              />
                            ) : (
                              <span className="text-mute">—</span>
                            )}
                          </td>
                          <td className="max-w-[18rem] px-3 py-2">
                            <span className="line-clamp-2 break-words">{v.title}</span>
                          </td>
                          <td className="px-3 py-2 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                          <td className="px-3 py-2 font-mono text-xs text-mute">{v.performance_bucket || "—"}</td>
                          <td className="px-3 py-2 font-mono text-xs">{v.asset_status}</td>
                          <td className="px-3 py-2 font-mono text-xs text-mute">
                            {v.width && v.height ? `${v.width}×${v.height}` : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <section className="space-y-2">
                <h2 className="font-mono text-xs uppercase tracking-wider text-mute">Job queue</h2>
                <div className="max-h-48 overflow-auto border border-line">
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b border-line font-mono text-[10px] uppercase text-mute">
                        <th className="px-3 py-2">Status</th>
                        <th className="px-3 py-2">Video</th>
                        <th className="px-3 py-2">Error</th>
                      </tr>
                    </thead>
                    <tbody>
                      {queue.map((j) => (
                        <tr key={j.id} className="border-b border-line/50">
                          <td className="px-3 py-1.5 font-mono text-xs">{j.status}</td>
                          <td className="px-3 py-1.5 text-xs">{j.video_title || j.youtube_video_id || "—"}</td>
                          <td className="px-3 py-1.5 font-mono text-[10px] text-rust">{j.error || ""}</td>
                        </tr>
                      ))}
                      {queue.length === 0 && (
                        <tr>
                          <td colSpan={3} className="px-3 py-3 text-mute">
                            No jobs yet
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}

          {tab !== "acquire" && (
            <p className="text-sm text-mute">Unlocks in a later Phase 5 slice.</p>
          )}
        </>
      )}
    </div>
  );
}
