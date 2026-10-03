"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  type ChannelListItem,
  type ThumbnailCoverage,
  type ThumbnailInspectDetail,
  type ThumbnailInspectListRow,
  type ThumbnailVideoRow,
  type TranscriptJob,
} from "@/lib/api";
import { ChannelChipRow, PageHero, SubTabNav } from "@/components/PageHero";
import { WorkflowGate } from "@/components/WorkflowGate";
import { fmtInt, fmtRatio, qualityClass } from "@/lib/format";
import { CohortsPanel } from "./CohortsPanel";

type Tab = "acquire" | "inspect" | "cohorts";
type CohortFilter = "all" | "breakout" | "normal" | "under";

const OPEN_JOB = new Set(["pending", "running", "retrying", "failed"]);
const BREAKOUT = new Set(["strong", "major_breakout", "breakout"]);
const UNDER = new Set(["under", "severe_under"]);

function sortJobsForQueue(jobs: TranscriptJob[]): TranscriptJob[] {
  return [...jobs].sort((a, b) => {
    const aOpen = OPEN_JOB.has(a.status) ? 0 : 1;
    const bOpen = OPEN_JOB.has(b.status) ? 0 : 1;
    if (aOpen !== bOpen) return aOpen - bOpen;
    const rank: Record<string, number> = { running: 0, retrying: 1, pending: 2, failed: 3 };
    return (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
  });
}

function jobLabel(jobType: string | undefined): string {
  if (jobType === "analyze_thumbnail") return "analyze";
  return "fetch";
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
    router.replace(p.toString() ? `/intelligence/thumbnails?${p.toString()}` : "/intelligence/thumbnails");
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
    if (j.some((job) => ["pending", "running", "retrying"].includes(job.status))) {
      setWatching(true);
    }
  }

  useEffect(() => {
    api.channels().then(setChannels).catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!channelId) return;
    setSelected(new Set());
    setMsg(null);
    setError(null);
    setWatching(false);
    load(channelId).catch((e) => setError(String(e)));
  }, [channelId]);

  useEffect(() => {
    if (!channelId || !watching) return;
    let cancelled = false;
    const tick = () => {
      load(channelId).catch(() => undefined);
    };
    tick();
    const t = setInterval(() => {
      if (!cancelled) tick();
    }, 1000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [channelId, watching]);

  useEffect(() => {
    if (!watching) return;
    if (!jobs.some((j) => ["pending", "running", "retrying"].includes(j.status))) {
      setWatching(false);
    }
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

  async function analyzeSelected() {
    if (!channelId || selected.size === 0) return;
    setError(null);
    try {
      const res = await api.analyzeThumbnails(channelId, {
        mode: "selected",
        video_ids: [...selected],
      });
      setMsg(`Analyze enqueued ${res.enqueued}`);
      setWatching(true);
      await load(channelId);
    } catch (e) {
      setError(String(e));
    }
  }

  async function analyzeCohort15() {
    if (!channelId) return;
    setError(null);
    try {
      const res = await api.analyzeThumbnails(channelId, { mode: "cohort15" });
      setMsg(`Analyze enqueued ${res.enqueued} (cohort15)`);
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

  const needsChannels = channels.length === 0;
  const needsAcquire =
    Boolean(channelId && coverage) && tab !== "acquire" && (coverage?.stored ?? 0) === 0;
  const needsAnalyze =
    Boolean(channelId && coverage) && tab === "cohorts" && (coverage?.analyzed ?? 0) === 0;

  return (
    <div className="page-enter min-w-0 space-y-8 sm:space-y-10">
      <PageHero
        title="Thumbnails"
        description={
          <>
            Preserve original packaging, then reverse-engineer visual patterns. Independent of
            Transcripts and Audience — only needs ingested videos.
          </>
        }
        needs={["Competitors ingest", "Acquire", "Inspect / Cohorts"]}
      />

      {error && (
        <div className="border border-rust/50 bg-rust/10 px-4 py-3 text-sm" role="alert">
          {error}
        </div>
      )}

      {needsChannels && (
        <WorkflowGate
          title="Ingest a channel first"
          body="Thumbnails attach to videos you already stored. Add a competitor on Competitors, then acquire originals here."
          href="/intelligence/competitors"
          cta="Go to Competitors"
        />
      )}

      <ChannelChipRow
        channels={channels}
        activeId={channelId}
        onSelect={(id) => setParams({ channel: id })}
      />

      {channelId && (
        <>
          <SubTabNav
            tabs={[
              { key: "acquire", label: "Acquire" },
              { key: "inspect", label: "Inspect" },
              { key: "cohorts", label: "Cohorts" },
            ]}
            active={tab}
            onChange={(key) => setParams({ tab: key })}
          />

          {needsAcquire && (
            <WorkflowGate
              title="Acquire thumbnails first"
              body="Inspect and Cohorts need stored thumbnail assets. Use Acquire to download originals for this channel."
              href={`/intelligence/thumbnails?channel=${encodeURIComponent(channelId)}`}
              cta="Go to Acquire"
            />
          )}

          {needsAnalyze && !needsAcquire && (
            <WorkflowGate
              title="Analyze thumbnails first"
              body="Cohorts compare visual patterns on analyzed assets. Switch to Acquire and run Analyze selected or Analyze 15."
              href={`/intelligence/thumbnails?channel=${encodeURIComponent(channelId)}`}
              cta="Go to Acquire"
            />
          )}

          {!needsAcquire && !needsAnalyze && tab === "acquire" && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="font-mono text-[11px] text-mute">
                  {coverage
                    ? `${fmtInt(coverage.eligible)} eligible · ${fmtInt(coverage.stored)} stored · ${fmtInt(
                        coverage.analyzed ?? 0
                      )} analyzed · ${fmtInt(coverage.missing)} missing · ${fmtInt(coverage.pending)} pending`
                    : "Loading coverage…"}
                  {watching ? " · watching jobs…" : ""}
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="bg-amber px-3 py-1.5 text-sm font-medium text-solid disabled:opacity-40"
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
                    className="border border-line px-3 py-1.5 text-sm hover:border-amber disabled:opacity-40"
                    disabled={selected.size === 0}
                    onClick={analyzeSelected}
                  >
                    {selected.size === 0 ? "Analyze selected" : `Analyze selected (${selected.size})`}
                  </button>
                  <button
                    type="button"
                    title="Up to 15 stored thumbs still missing analysis."
                    className="border border-line px-3 py-1.5 text-sm hover:border-amber"
                    onClick={analyzeCohort15}
                  >
                    Analyze 15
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
                                if (next.has(v.id)) next.delete(v.id);
                                else next.add(v.id);
                                setSelected(next);
                              }}
                            />
                          </td>
                          <td className="px-3 py-2">
                            {imgSrc ? (
                              // eslint-disable-next-line @next/next/no-img-element
                              <img src={imgSrc} alt="" className="h-10 w-[72px] object-cover" />
                            ) : (
                              <span className="text-mute">—</span>
                            )}
                          </td>
                          <td className="max-w-[18rem] px-3 py-2">
                            <span className="line-clamp-2 break-words">{v.title}</span>
                          </td>
                          <td className="px-3 py-2 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                          <td className="px-3 py-2 font-mono text-xs text-mute">{v.performance_bucket || "—"}</td>
                          <td className={`px-3 py-2 font-mono text-xs ${qualityClass(v.asset_status)}`}>
                            {v.asset_status}
                          </td>
                          <td className="px-3 py-2 font-mono text-xs text-mute">
                            {v.width && v.height ? `${v.width}×${v.height}` : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <section className="border border-line">
                <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
                  <h3 className="text-sm font-medium">Job queue</h3>
                  <button
                    type="button"
                    className="border border-line px-2 py-1 text-xs hover:border-amber disabled:opacity-40"
                    disabled={!jobs.some((j) => j.status === "completed" || j.status === "failed")}
                    onClick={clearJobs}
                  >
                    Clear
                  </button>
                </div>
                <ul className="max-h-48 divide-y divide-line overflow-y-auto">
                  {jobs.length === 0 && <li className="px-3 py-3 text-xs text-mute">No thumbnail jobs yet.</li>}
                  {queue.map((j) => (
                    <li key={j.id} className="px-3 py-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className={`font-mono text-[11px] ${qualityClass(j.status)}`}>
                          {jobLabel(j.job_type)} · {j.status}
                        </span>
                        <span className="font-mono text-[10px] text-mute">
                          {(j.progress as { stage?: string } | null)?.stage || "queued"}
                          {j.skipped_count ? ` · ${fmtInt(j.skipped_count)} skip` : ""}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-1 text-xs text-paper/80">{j.video_title || j.input_ref}</p>
                      {j.error && <p className="mt-1 text-[11px] text-rust">{j.error}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            </>
          )}

          {tab === "inspect" && !needsAcquire && <InspectPanel channelId={channelId} />}

          {tab === "cohorts" && !needsAcquire && !needsAnalyze && (
            <CohortsPanel channelId={channelId} />
          )}
        </>
      )}
    </div>
  );
}

function InspectPanel({ channelId }: { channelId: string }) {
  const [rows, setRows] = useState<ThumbnailInspectListRow[]>([]);
  const [filter, setFilter] = useState<CohortFilter>("all");
  const [videoId, setVideoId] = useState("");
  const [detail, setDetail] = useState<ThumbnailInspectDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErr(null);
    setDetail(null);
    setVideoId("");
    setFilter("all");
    setRows([]);
    api
      .thumbnailsInspectVideos(channelId)
      .then((list) => {
        if (cancelled) return;
        setRows(list);
        const first = list.find((r) => r.analysis_status === "analyzed") || list[0];
        setVideoId(first?.id || "");
      })
      .catch((e) => {
        if (cancelled) return;
        setErr(e instanceof Error ? e.message : "Failed to load");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [channelId]);

  useEffect(() => {
    if (!videoId) {
      setDetail(null);
      return;
    }
    if (rows.length > 0 && !rows.some((r) => r.id === videoId)) return;
    let cancelled = false;
    setErr(null);
    api
      .thumbnailsInspect(channelId, videoId)
      .then((d) => {
        if (!cancelled) setDetail(d);
      })
      .catch((e) => {
        if (cancelled) return;
        setErr(e instanceof Error ? e.message : "Failed to load inspect");
      });
    return () => {
      cancelled = true;
    };
  }, [channelId, videoId, rows]);

  const filtered = useMemo(() => {
    return rows.filter((r) => {
      const b = r.performance_bucket || "";
      if (filter === "breakout") return BREAKOUT.has(b);
      if (filter === "normal") return b === "normal";
      if (filter === "under") return UNDER.has(b);
      return true;
    });
  }, [rows, filter]);

  const chips: string[] = [];
  if (detail?.analysis_status === "analyzed") {
    if (detail.visible_text) chips.push(`text: ${detail.visible_text.slice(0, 40)}`);
    if (detail.text_density) chips.push(`density ${detail.text_density}`);
    if (detail.numbers_present) chips.push("numbers");
    if (detail.currency_present) chips.push("currency");
    if (detail.percent_present) chips.push("percent");
    for (const b of detail.primary_brands || []) chips.push(b);
    if (detail.layout) chips.push(detail.layout);
    if (detail.primary_subject) chips.push(detail.primary_subject);
    if (detail.primary_archetype) chips.push(detail.primary_archetype);
  }

  return (
    <div className="space-y-3">
      {err && <p className="text-sm text-rust">{err}</p>}
      {loading && <p className="text-sm text-mute">Loading inspect…</p>}
      {!loading && rows.length === 0 && (
        <p className="border border-line px-4 py-8 text-sm text-mute">
          No eligible videos. Acquire thumbnails on the Acquire tab first.
        </p>
      )}
      {!loading && rows.length > 0 && !rows.some((r) => r.analysis_status === "analyzed") && (
        <p className="text-sm text-mute">
          Stored thumbs need analysis — open Acquire and run Analyze selected / Analyze 15.
        </p>
      )}

      <div className="grid min-h-[28rem] min-w-0 grid-cols-1 overflow-hidden border border-line lg:grid-cols-[minmax(0,13.75rem)_minmax(0,1fr)_minmax(0,12.5rem)]">
        <aside className="min-w-0 border-b border-line lg:border-b-0 lg:border-r">
          <div className="flex flex-nowrap gap-1 overflow-x-auto border-b border-line px-2 py-2">
            {(
              [
                ["all", "All"],
                ["breakout", "Breakout"],
                ["normal", "Normal"],
                ["under", "Under"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={`shrink-0 px-2 py-0.5 font-mono text-[10px] ${
                  filter === key ? "border border-amber text-amber" : "border border-line text-mute"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <ul className="max-h-[min(60vh,32rem)] overflow-y-auto">
            {filtered.map((r) => {
              const on = r.id === videoId;
              const dim = r.analysis_status !== "analyzed";
              return (
                <li key={r.id} className="min-w-0">
                  <button
                    type="button"
                    onClick={() => setVideoId(r.id)}
                    className={`w-full min-w-0 border-b border-line px-3 py-2 text-left ${
                      on ? "border-l-2 border-l-amber bg-paper/5" : ""
                    } ${dim ? "opacity-55" : ""}`}
                  >
                    <div className="line-clamp-2 break-words text-xs">{r.title}</div>
                    <div className="mt-1 flex min-w-0 justify-between gap-2 font-mono text-[10px] text-mute">
                      <span className="shrink-0">{fmtRatio(r.relative_performance)}</span>
                      <span className="truncate">{r.analysis_status}</span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        </aside>

        <div className="min-w-0 overflow-hidden border-b border-line p-4 lg:border-b-0 lg:border-r">
          {!detail && <p className="text-sm text-mute">Select a video.</p>}
          {detail && (
            <>
              <div className="flex min-w-0 flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <h2 className="break-words text-base font-medium leading-snug">{detail.title}</h2>
                  <p className="mt-1 font-mono text-[10px] text-mute">
                    {detail.performance_bucket || "—"} · {fmtRatio(detail.relative_performance)}
                  </p>
                </div>
              </div>

              {detail.asset_id ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={api.thumbnailAssetImageUrl(channelId, detail.asset_id)}
                  alt=""
                  className="mt-4 max-h-64 w-full object-contain bg-black/20"
                />
              ) : (
                <p className="mt-4 text-sm text-mute">No stored asset — Acquire first.</p>
              )}

              {detail.analysis_status !== "analyzed" && (
                <p className="mt-4 text-sm text-mute">
                  Status: {detail.analysis_status}. Run Analyze on Acquire to fill this panel.
                </p>
              )}

              {detail.analysis_status === "analyzed" && (
                <div className="mt-4 flex flex-wrap gap-1.5">
                  {[...new Set(chips)].map((c) => (
                    <span key={c} className="border border-line px-2 py-0.5 font-mono text-[10px] text-mute">
                      {c}
                    </span>
                  ))}
                </div>
              )}
            </>
          )}
        </div>

        <aside className="min-w-0 overflow-y-auto p-4">
          {!detail || detail.analysis_status !== "analyzed" ? (
            <p className="text-sm text-mute">Analysis details appear after Analyze.</p>
          ) : (
            <dl className="space-y-3 font-mono text-[11px]">
              <div>
                <dt className="text-mute">Emotion</dt>
                <dd className="text-paper">
                  {detail.primary_emotion}
                  {detail.secondary_emotions?.length
                    ? ` · ${detail.secondary_emotions.join(", ")}`
                    : ""}
                </dd>
              </div>
              <div>
                <dt className="text-mute">Conflict</dt>
                <dd className="text-paper">{detail.visual_conflict}</dd>
              </div>
              <div>
                <dt className="text-mute">Face / logo</dt>
                <dd className="text-paper">
                  face {detail.face_present ? `yes (${detail.face_count})` : "no"} · logo{" "}
                  {detail.logo_present ? `yes (${detail.brand_count})` : "no"}
                </dd>
              </div>
              <div>
                <dt className="text-mute">Title ↔ thumb</dt>
                <dd className="text-paper">{detail.title_thumb_relationship}</dd>
              </div>
              <div>
                <dt className="text-mute">Confidence</dt>
                <dd className="text-paper">
                  {detail.confidence != null ? detail.confidence.toFixed(2) : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-mute">Evidence</dt>
                <dd className="whitespace-pre-wrap text-paper/90">{detail.evidence_notes || "—"}</dd>
              </div>
              <div>
                <dt className="text-mute">Model · cost</dt>
                <dd className="text-paper">
                  {detail.model || "—"}
                  {detail.cost_usd != null ? ` · $${detail.cost_usd.toFixed(4)}` : ""}
                </dd>
              </div>
            </dl>
          )}
        </aside>
      </div>
    </div>
  );
}
