"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  type ChannelListItem,
  type FrameworkCoverage,
  type FrameworkStructureDetail,
  type FrameworkStructureListRow,
  type FrameworkVideoRow,
  type TranscriptJob,
} from "@/lib/api";
import { ChannelChipRow, PageHero, SubTabNav } from "@/components/PageHero";
import { WorkflowGate } from "@/components/WorkflowGate";
import { fmtDate, fmtDuration, fmtInt, fmtRatio, fmtTimestamp, qualityClass } from "@/lib/format";
import { CohortsPanel } from "./CohortsPanel";
import { TitlesPanel } from "./TitlesPanel";

type Tab = "analyze" | "structure" | "cohorts" | "titles";
type CohortFilter = "all" | "breakout" | "normal" | "under";

const OPEN_JOB = new Set(["pending", "running", "retrying", "failed"]);
const BREAKOUT = new Set(["major_outlier", "breakout", "strong"]);
const UNDER = new Set(["underperformer", "severe_underperformer"]);

const FINGERPRINT_COLORS: Record<string, string> = {
  hook: "bg-amber text-solid",
  context: "bg-[#4a4638] text-paper",
  body: "bg-[#3a4a3c] text-paper",
  conflict: "bg-[#5a3a3a] text-paper",
  reveal: "bg-[#3a4a58] text-paper",
  close: "bg-[#2a2a26] text-mute",
  other: "bg-line text-mute",
};

function sortJobsForQueue(jobs: TranscriptJob[]): TranscriptJob[] {
  return [...jobs].sort((a, b) => {
    const aOpen = OPEN_JOB.has(a.status) ? 0 : 1;
    const bOpen = OPEN_JOB.has(b.status) ? 0 : 1;
    if (aOpen !== bOpen) return aOpen - bOpen;
    const rank: Record<string, number> = { running: 0, retrying: 1, pending: 2, failed: 3 };
    return (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
  });
}

function fmtMoney(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `$${n.toFixed(3)}`;
}

export default function FrameworksRoute() {
  return (
    <Suspense fallback={<p className="text-mute">Loading…</p>}>
      <FrameworksPage />
    </Suspense>
  );
}

function FrameworksPage() {
  const router = useRouter();
  const params = useSearchParams();
  const channelId = params.get("channel") || "";
  const rawTab = params.get("tab") || "analyze";
  const tab: Tab =
    rawTab === "structure" || rawTab === "cohorts" || rawTab === "titles" ? rawTab : "analyze";

  const [channels, setChannels] = useState<ChannelListItem[]>([]);
  const [coverage, setCoverage] = useState<FrameworkCoverage | null>(null);
  const [videos, setVideos] = useState<FrameworkVideoRow[]>([]);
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
    if (tb && tb !== "analyze") p.set("tab", tb);
    router.replace(p.toString() ? `/intelligence/frameworks?${p.toString()}` : "/intelligence/frameworks");
  }

  async function loadChannels() {
    const list = await api.channels();
    setChannels(list);
    if (!channelId && list[0]) setParams({ channel: list[0].id });
  }

  async function loadChannel(id: string) {
    const [cov, vids, jobList] = await Promise.all([
      api.frameworksCoverage(id),
      api.frameworksVideos(id),
      api.frameworksJobs(id),
    ]);
    setCoverage(cov);
    setVideos(vids);
    setJobs(jobList);
    if (jobList.some((j) => ["pending", "running", "retrying"].includes(j.status))) {
      setWatching(true);
    }
  }

  useEffect(() => {
    loadChannels().catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!channelId) return;
    setError(null);
    loadChannel(channelId).catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channelId]);

  useEffect(() => {
    if (!watching || !channelId) return;
    const t = setInterval(() => {
      loadChannel(channelId).catch(() => undefined);
    }, 2500);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watching, channelId]);

  useEffect(() => {
    if (!watching) return;
    if (!jobs.some((j) => ["pending", "running", "retrying"].includes(j.status))) {
      setWatching(false);
    }
  }, [jobs, watching]);

  const counts = useMemo(
    () => ({
      all: videos.length,
      missing: videos.filter((v) => v.analysis_status === "missing").length,
      chunksReady: videos.filter((v) => v.analysis_status === "chunks_ready").length,
      structured: videos.filter((v) => v.analysis_status === "structured").length,
    }),
    [videos]
  );

  async function prepareChunks() {
    if (!channelId || selected.size === 0) return;
    setMsg(null);
    try {
      const res = await api.analyzeFrameworks(channelId, {
        mode: "selected",
        stage: "chunks",
        video_ids: [...selected],
      });
      setMsg(
        res.enqueued
          ? `Enqueued ${res.enqueued} prepare-chunks job${res.enqueued === 1 ? "" : "s"} (no LLM).`
          : "Nothing to prepare — selected videos already have chunks."
      );
      if (res.enqueued > 0) setWatching(true);
      await loadChannel(channelId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Prepare chunks failed");
    }
  }

  async function extractStructure() {
    if (!channelId || selected.size === 0) return;
    setMsg(null);
    try {
      const res = await api.analyzeFrameworks(channelId, {
        mode: "selected",
        stage: "structure",
        video_ids: [...selected],
      });
      setMsg(
        res.enqueued
          ? `Enqueued ${res.enqueued} structure extract job${res.enqueued === 1 ? "" : "s"}${
              selected.size > 30 ? ` (cap 30; ${selected.size - 30} still ticked)` : ""
            }`
          : "Nothing new — already structured for current transcript, or not eligible."
      );
      if (res.enqueued > 0) setWatching(true);
      await loadChannel(channelId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Extract structure failed");
    }
  }

  async function extractCohort15() {
    if (!channelId) return;
    setMsg(null);
    try {
      const res = await api.analyzeFrameworks(channelId, { mode: "cohort15", stage: "structure" });
      const picked = res.video_ids ?? [];
      if (picked.length) setSelected(new Set(picked));
      const n = picked.length;
      setMsg(
        n === 0
          ? "No eligible videos for cohort pick."
          : res.enqueued
            ? `Cohort pick: ${n} videos. Enqueued ${res.enqueued} structure job${res.enqueued === 1 ? "" : "s"}; checkboxes updated.`
            : `Cohort pick: ${n} videos. Nothing new to enqueue — already structured or queued. Checkboxes updated.`
      );
      if (res.enqueued > 0) setWatching(true);
      await loadChannel(channelId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Extract structure failed");
    }
  }

  async function clearSettled() {
    if (!channelId) return;
    setMsg(null);
    try {
      const res = await api.clearFrameworkJobs(channelId);
      setMsg(res.cleared ? `Cleared ${res.cleared} settled job${res.cleared === 1 ? "" : "s"}.` : "Nothing settled to clear.");
      await loadChannel(channelId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Clear failed");
    }
  }

  function toggle(id: string) {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  }

  function toggleAllVisible() {
    if (selected.size === videos.length) setSelected(new Set());
    else setSelected(new Set(videos.map((v) => v.id)));
  }

  const needsChannels = channels.length === 0;
  const needsTranscripts =
    Boolean(channelId && coverage) && (coverage?.eligible ?? 0) === 0;

  return (
    <div className="page-enter min-w-0 space-y-8 sm:space-y-10">
      <PageHero
        title="Frameworks"
        description={
          <>
            Reverse-engineer how winners are built — evidence, not advice. Prepare chunks first
            (free), then Extract structure (LLM). Structure inspects sections, hooks, and archetype.
          </>
        }
        needs={["Competitors ingest", "Transcripts (usable)", "Frameworks"]}
      />

      {error && (
        <div className="border border-rust/50 bg-rust/10 px-4 py-3 text-sm" role="alert">
          {error}
        </div>
      )}

      {needsChannels && (
        <WorkflowGate
          title="Ingest a channel first"
          body="Frameworks run on videos you already stored. Add a competitor on Competitors, then fetch transcripts."
          href="/intelligence/competitors"
          cta="Go to Competitors"
        />
      )}

      <ChannelChipRow
        channels={channels}
        activeId={channelId}
        onSelect={(id) => setParams({ channel: id })}
      />

      {needsTranscripts && channelId && (
        <WorkflowGate
          title="Usable transcripts required"
          body="Structure extraction only runs on long-form videos with excellent, good, or usable transcripts. Fetch transcripts for this channel before analyzing frameworks."
          href={`/intelligence/transcripts?channel=${encodeURIComponent(channelId)}`}
          cta="Go to Transcripts"
        />
      )}

      {channelId && (
        <>
          <SubTabNav
            tabs={[
              { key: "analyze", label: "Analyze" },
              { key: "structure", label: "Structure" },
              { key: "cohorts", label: "Cohorts" },
              { key: "titles", label: "Titles" },
            ]}
            active={tab}
            onChange={(key) => setParams({ tab: key })}
          />

          {!needsTranscripts && tab === "analyze" && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="font-mono text-[11px] text-mute">
                  {coverage
                    ? `${fmtInt(coverage.eligible)} eligible · ${fmtInt(coverage.analyzed)} structured · ${fmtInt(
                        coverage.chunks_ready ?? 0
                      )} chunks_ready · ${fmtInt(coverage.missing)} missing · ${fmtInt(coverage.pending)} pending · ${
                        coverage.prompt_version || coverage.analysis_version
                      }`
                    : "Loading coverage…"}
                  {watching ? " · watching jobs…" : ""}
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="bg-amber px-3 py-1.5 text-sm font-medium text-solid disabled:opacity-40"
                    disabled={selected.size === 0}
                    onClick={extractStructure}
                  >
                    {selected.size === 0 ? "Extract structure" : `Extract structure (${selected.size})`}
                  </button>
                  <button
                    type="button"
                    title="Picks up to 5 winners + 5 mid + 5 underperformers by relative performance, then extracts structure."
                    className="border border-amber px-3 py-1.5 text-sm text-amber hover:bg-amber/10"
                    onClick={extractCohort15}
                  >
                    Extract 15 for cohort test
                  </button>
                  <button
                    type="button"
                    title="Build transcript chunks only (no Anthropic call). Skips videos that already have chunks."
                    className="border border-line px-3 py-1.5 text-sm hover:border-amber disabled:opacity-40"
                    disabled={selected.size === 0}
                    onClick={prepareChunks}
                  >
                    {selected.size === 0 ? "Prepare chunks" : `Prepare chunks (${selected.size})`}
                  </button>
                </div>
              </div>
              {msg && <p className="text-sm text-mute">{msg}</p>}
              <p className="font-mono text-[10px] text-mute">
                All {fmtInt(counts.all)} · missing {fmtInt(counts.missing)} · chunks_ready{" "}
                {fmtInt(counts.chunksReady)} · structured {fmtInt(counts.structured)}
              </p>

              <div className="max-h-[min(62vh,36rem)] overflow-auto border border-line">
                <table className="w-full min-w-[780px] text-left text-sm">
                  <thead className="sticky top-0 z-10 bg-ink">
                    <tr className="border-b border-line font-mono text-[10px] uppercase tracking-wider text-mute">
                      <th className="bg-ink px-3 py-2">
                        <input
                          type="checkbox"
                          checked={videos.length > 0 && selected.size === videos.length}
                          onChange={toggleAllVisible}
                        />
                      </th>
                      <th className="bg-ink px-3 py-2">Title</th>
                      <th className="bg-ink px-3 py-2">Rel perf</th>
                      <th className="bg-ink px-3 py-2">Bucket</th>
                      <th className="bg-ink px-3 py-2">Transcript</th>
                      <th className="bg-ink px-3 py-2">Analysis</th>
                      <th className="bg-ink px-3 py-2">Chunks</th>
                      <th className="bg-ink px-3 py-2">Cost</th>
                      <th className="bg-ink px-3 py-2">Last run</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {videos.map((v) => (
                      <tr key={v.id} className="hover:bg-paper/5">
                        <td className="px-3 py-2">
                          <input type="checkbox" checked={selected.has(v.id)} onChange={() => toggle(v.id)} />
                        </td>
                        <td className="px-3 py-2">
                          <div className="line-clamp-2 max-w-md break-words">{v.title}</div>
                        </td>
                        <td className="px-3 py-2 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                        <td className="px-3 py-2 font-mono text-xs text-mute">{v.performance_bucket || "—"}</td>
                        <td className={`px-3 py-2 font-mono text-xs ${qualityClass(v.transcript_quality || "")}`}>
                          {v.transcript_quality || "—"}
                        </td>
                        <td className={`px-3 py-2 font-mono text-xs ${qualityClass(v.analysis_status)}`}>
                          {v.analysis_status}
                        </td>
                        <td className="px-3 py-2 font-mono text-xs">{fmtInt(v.chunk_count)}</td>
                        <td className="px-3 py-2 font-mono text-xs text-mute">
                          {v.analysis_status === "structured" ? fmtMoney(v.cost_usd) : "—"}
                        </td>
                        <td className="px-3 py-2 font-mono text-xs text-mute">{fmtDate(v.last_run_at)}</td>
                      </tr>
                    ))}
                    {videos.length === 0 && (
                      <tr>
                        <td colSpan={9} className="px-3 py-6 text-center text-sm text-mute">
                          No eligible long-form transcripts on this channel.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>

              <p className="text-right font-mono text-xs text-mute">
                Total structure cost · {fmtMoney(coverage?.total_cost_usd ?? 0)}
              </p>

              <section className="border border-line">
                <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
                  <h3 className="text-sm font-medium">Job queue</h3>
                  <button
                    type="button"
                    className="border border-line px-2 py-1 text-xs hover:border-amber disabled:opacity-40"
                    disabled={!jobs.some((j) => j.status === "completed" || j.status === "failed")}
                    onClick={clearSettled}
                  >
                    Clear
                  </button>
                </div>
                <ul className="max-h-48 divide-y divide-line overflow-y-auto">
                  {jobs.length === 0 && <li className="px-3 py-3 text-xs text-mute">No analyze jobs yet.</li>}
                  {sortJobsForQueue(jobs).map((j) => (
                    <li key={j.id} className="px-3 py-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className={`font-mono text-[11px] ${qualityClass(j.status)}`}>
                          {(j.progress as { work?: string } | null)?.work === "chunks" ? "chunks" : "structure"} ·{" "}
                          {j.status}
                        </span>
                        <span className="font-mono text-[10px] text-mute">
                          {(j.progress as { work?: string } | null)?.work === "chunks"
                            ? `${fmtInt(j.item_count)} chunks`
                            : `${fmtInt(j.item_count)} sections`}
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

          {!needsTranscripts && tab === "structure" && <StructurePanel channelId={channelId} />}

          {!needsTranscripts && tab === "cohorts" && <CohortsPanel channelId={channelId} />}

          {!needsTranscripts && tab === "titles" && <TitlesPanel channelId={channelId} />}
        </>
      )}
    </div>
  );
}

function StructurePanel({ channelId }: { channelId: string }) {
  const [rows, setRows] = useState<FrameworkStructureListRow[]>([]);
  const [filter, setFilter] = useState<CohortFilter>("all");
  const [videoId, setVideoId] = useState<string>("");
  const [detail, setDetail] = useState<FrameworkStructureDetail | null>(null);
  const [activeIdx, setActiveIdx] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErr(null);
    setDetail(null);
    setVideoId("");
    setActiveIdx(0);
    setFilter("all");
    setRows([]);
    api
      .frameworksStructureVideos(channelId)
      .then((list) => {
        if (cancelled) return;
        setRows(list);
        const firstStructured = list.find((r) => r.structure_status === "structured");
        setVideoId(firstStructured?.id || list[0]?.id || "");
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
    // Don't fetch a video that isn't on the current channel's list (stale after switch).
    if (rows.length > 0 && !rows.some((r) => r.id === videoId)) {
      return;
    }
    let cancelled = false;
    setErr(null);
    api
      .frameworksStructure(channelId, videoId)
      .then((d) => {
        if (cancelled) return;
        setDetail(d);
        setActiveIdx(0);
      })
      .catch((e) => {
        if (cancelled) return;
        const raw = e instanceof Error ? e.message : "Failed to load structure";
        try {
          const parsed = JSON.parse(raw) as { detail?: string };
          setErr(parsed.detail || raw);
        } catch {
          setErr(raw);
        }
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

  const section = detail?.sections[activeIdx] || null;

  return (
    <div className="space-y-3">
      {err && <p className="text-sm text-rust">{err}</p>}
      {loading && <p className="text-sm text-mute">Loading structure…</p>}
      {!loading && rows.length === 0 && (
        <p className="border border-line px-4 py-8 text-sm text-mute">
          No eligible videos. Fetch excellent transcripts first, then run Analyze.
        </p>
      )}
      {!loading && rows.length > 0 && !rows.some((r) => r.structure_status === "structured") && (
        <p className="text-sm text-mute">
          Videos have chunks but no structure yet — open Analyze and run Extract structure / Extract 15.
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
              const dim = r.structure_status !== "structured";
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
                      <span className="truncate">{r.structure_status}</span>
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
                  <h2 className="break-words text-base font-medium leading-snug">{detail.video.title}</h2>
                  <p className="mt-1 break-words font-mono text-[10px] text-mute">
                    {fmtDate(detail.video.published_at)} · {fmtDuration(detail.video.duration_seconds)}
                    {detail.video.view_count != null ? ` · ${fmtInt(detail.video.view_count)} views` : ""}
                  </p>
                </div>
                <div className="shrink-0 border border-line px-2 py-1 font-mono text-xs text-amber">
                  {fmtRatio(detail.video.relative_performance)} rel
                </div>
              </div>

              {detail.status !== "structured" && (
                <p className="mt-4 text-sm text-mute">
                  Status: {detail.status}. Run Extract structure on Analyze to fill this panel.
                </p>
              )}

              {detail.status === "structured" && detail.sections.length > 0 && (
                <>
                  <p className="mb-2 mt-4 font-mono text-[10px] uppercase tracking-wider text-mute">
                    Structure fingerprint
                  </p>
                  <div className="flex h-7 min-w-0 overflow-hidden border border-line">
                    {detail.sections.map((s, i) => {
                      const w = Math.max(s.pct_duration || 4, 3);
                      return (
                        <button
                          key={s.section_index}
                          type="button"
                          title={`${s.role} ${Math.round(s.pct_duration || 0)}%`}
                          onClick={() => setActiveIdx(i)}
                          className={`flex min-w-0 items-center justify-center truncate px-0.5 font-mono text-[9px] ${
                            FINGERPRINT_COLORS[s.role] || FINGERPRINT_COLORS.other
                          } ${i === activeIdx ? "ring-1 ring-inset ring-paper" : ""}`}
                          style={{ flex: `${w} 1 0%` }}
                        >
                          {s.role.slice(0, 4)}
                        </button>
                      );
                    })}
                  </div>

                  {section && (
                    <div className="mt-4 min-w-0 overflow-hidden border border-line p-3">
                      <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
                        <p className="min-w-0 break-words text-sm font-medium text-amber">
                          {section.role}{" "}
                          <span className="font-normal text-mute">
                            {fmtTimestamp(section.start_seconds)} – {fmtTimestamp(section.end_seconds)}
                            {section.pct_duration != null ? ` · ${Math.round(section.pct_duration)}%` : ""}
                          </span>
                        </p>
                        <span className="shrink-0 font-mono text-[10px] text-mute">
                          section {activeIdx + 1} / {detail.sections.length}
                        </span>
                      </div>
                      {section.devices.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1">
                          {section.devices.map((d) => (
                            <span
                              key={d}
                              className="max-w-full break-all border border-amber px-1.5 py-0.5 font-mono text-[10px] text-amber"
                            >
                              {d}
                            </span>
                          ))}
                        </div>
                      )}
                      <p className="mt-3 font-mono text-[10px] uppercase tracking-wider text-mute">Function</p>
                      <p className="mt-1 break-words text-sm text-paper/90">{section.function_text || "—"}</p>
                      <p className="mt-3 font-mono text-[10px] uppercase tracking-wider text-mute">
                        Evidence (transcript)
                      </p>
                      <pre className="mt-1 max-w-full overflow-x-auto whitespace-pre-wrap break-words border border-line bg-paper/5 p-2 font-mono text-[11px] leading-relaxed text-paper/80">
                        {section.evidence_quote || "(no quote)"}
                      </pre>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>

        <aside className="min-w-0 overflow-hidden p-3">
          {detail?.summary ? (
            <>
              <p className="font-mono text-[10px] uppercase tracking-wider text-mute">Archetype</p>
              <p className="mt-1 break-words text-sm font-medium text-amber">{detail.summary.archetype}</p>
              <p className="mt-1 break-words text-xs leading-relaxed text-mute">{detail.summary.archetype_rationale}</p>
              <p className="mt-4 font-mono text-[10px] uppercase tracking-wider text-mute">Timing</p>
              <dl className="mt-2 space-y-2 font-mono text-[11px]">
                <div className="min-w-0">
                  <dt className="text-mute">First stake</dt>
                  <dd className="break-words">
                    {detail.summary.timing.first_stake_start != null
                      ? `${fmtTimestamp(detail.summary.timing.first_stake_start)} – ${fmtTimestamp(
                          detail.summary.timing.first_stake_end || 0
                        )}`
                      : "—"}
                  </dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-mute">Conflict peak</dt>
                  <dd className="break-words">
                    {detail.summary.timing.conflict_peak_start != null
                      ? `${fmtTimestamp(detail.summary.timing.conflict_peak_start)} – ${fmtTimestamp(
                          detail.summary.timing.conflict_peak_end || 0
                        )}`
                      : "—"}
                  </dd>
                </div>
                <div className="min-w-0">
                  <dt className="text-mute">Reveal</dt>
                  <dd className="break-words">
                    {detail.summary.timing.reveal_start != null
                      ? `${fmtTimestamp(detail.summary.timing.reveal_start)} – ${fmtTimestamp(
                          detail.summary.timing.reveal_end || 0
                        )}`
                      : "—"}
                  </dd>
                </div>
              </dl>
              <p className="mt-4 break-words border-t border-line pt-3 font-mono text-[10px] text-mute">
                {detail.summary.model} · {fmtMoney(detail.summary.cost_usd)}              </p>
            </>
          ) : (
            <p className="text-xs text-mute">Archetype appears after structure extract.</p>
          )}
        </aside>
      </div>
    </div>
  );
}
