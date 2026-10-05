"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  type DiscoveryCandidate,
  type Job,
} from "@/lib/api";
import { PageHero } from "@/components/PageHero";
import { fmtInt } from "@/lib/format";

function fmtScore(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return n.toFixed(0);
}

function sourceLabel(kind: string): string {
  if (kind === "external_youtube") return "External YouTube";
  if (kind === "dataforseo") return "DataForSEO";
  if (kind === "mixed") return "Mixed";
  return kind;
}

function jobInFlight(job: Job | undefined | null): boolean {
  if (!job) return false;
  return ["pending", "running", "retrying"].includes(job.status);
}

export default function DiscoveryPage() {
  const [items, setItems] = useState<DiscoveryCandidate[]>([]);
  const [total, setTotal] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const [providers, setProviders] = useState<Record<string, unknown>>({});
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selected, setSelected] = useState<DiscoveryCandidate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [watching, setWatching] = useState(false);
  const [contentType, setContentType] = useState("all");
  const [includeDataforseo, setIncludeDataforseo] = useState(false);
  const watchedJobId = useRef<string | null>(null);

  const load = useCallback(
    async (opts?: { soft?: boolean }) => {
      const soft = Boolean(opts?.soft);
      setError(null);
      if (!soft) setLoading(true);
      try {
        const [body, jobList] = await Promise.all([
          api.discoveryCandidates({
            content_type: contentType === "all" ? undefined : contentType,
            limit: 100,
          }),
          api.discoveryJobs(),
        ]);
        setItems(body.items);
        setTotal(body.total);
        setNote(body.note);
        setProviders(body.providers || {});
        setJobs(jobList);
        setSelected((prev) =>
          prev && !body.items.some((i) => i.id === prev.id) ? null : prev
        );
        return jobList;
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load discovery");
        return null;
      } finally {
        if (!soft) setLoading(false);
      }
    },
    [contentType]
  );

  useEffect(() => {
    void (async () => {
      const jobList = await load();
      const latest = jobList?.[0];
      if (jobInFlight(latest)) {
        watchedJobId.current = latest!.id;
        setWatching(true);
      }
    })();
  }, [load]);

  // Poll while a discovery job is in flight so the table updates without a manual refresh.
  useEffect(() => {
    if (!watching) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    async function tick() {
      try {
        const jobList = await load({ soft: true });
        if (cancelled) return;
        const latest = jobList?.[0];
        const targetId = watchedJobId.current;
        const target = targetId
          ? jobList?.find((j) => j.id === targetId) || latest
          : latest;
        if (!jobInFlight(target)) {
          setWatching(false);
          setStarting(false);
          watchedJobId.current = null;
          return;
        }
      } catch {
        /* keep polling */
      }
      if (!cancelled) timer = setTimeout(tick, 2000);
    }

    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [watching, load]);

  async function onRun() {
    setError(null);
    setStarting(true);
    try {
      const res = await api.discoveryRun({ include_dataforseo: includeDataforseo });
      watchedJobId.current = res.job.id;
      setJobs((prev) => [res.job, ...prev.filter((j) => j.id !== res.job.id)]);
      setWatching(true);
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to start discovery");
      setStarting(false);
      setWatching(false);
      watchedJobId.current = null;
    }
  }

  async function onReject(id: string) {
    setError(null);
    try {
      await api.discoveryReject(id);
      setSelected(null);
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reject failed");
    }
  }

  const ytOk = Boolean(providers.youtube);
  const dfsOk = Boolean(providers.dataforseo);
  const latest = jobs[0];
  const busy = starting || watching || jobInFlight(latest);

  return (
    <div className="space-y-6">
      <PageHero
        title="Discovery"
        description="External YouTube search + optional DataForSEO news/trends — story inputs for Phase 7, not a publish queue."
      />

      <div className="flex flex-wrap items-end gap-3">
        <button
          type="button"
          onClick={() => void onRun()}
          disabled={busy}
          className="border border-amber/60 bg-amber/10 px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-amber transition hover:bg-amber/20 disabled:opacity-50"
        >
          {busy ? "Running…" : "Run Discovery"}
        </button>
        <label
          className={`flex cursor-pointer items-center gap-2 border px-3 py-1.5 font-mono text-[11px] tracking-[0.08em] transition ${
            includeDataforseo && dfsOk
              ? "border-amber/60 bg-amber/10 text-amber"
              : "border-line text-mute hover:text-paper"
          } ${!dfsOk || busy ? "cursor-not-allowed opacity-50" : ""}`}
          title={
            dfsOk
              ? "When on, this run includes DataForSEO news/trends"
              : "DataForSEO credentials not configured"
          }
        >
          <input
            type="checkbox"
            className="accent-amber"
            checked={includeDataforseo}
            disabled={!dfsOk || busy}
            onChange={(e) => setIncludeDataforseo(e.target.checked)}
          />
          DataForSEO {includeDataforseo ? "on" : "off"}
        </label>
        <label className="flex flex-col gap-1 font-mono text-[10px] tracking-[0.08em] text-mute">
          Type
          <select
            value={contentType}
            onChange={(e) => setContentType(e.target.value)}
            className="border border-line bg-ink px-2 py-1.5 text-sm text-paper"
          >
            <option value="all">All</option>
            <option value="timely">Timely</option>
            <option value="evergreen">Evergreen</option>
            <option value="hybrid">Hybrid</option>
          </select>
        </label>
        <span className="font-mono text-[11px] text-mute">{fmtInt(total)} candidates</span>
        <span className="font-mono text-[11px] text-mute">
          YouTube {ytOk ? "ready" : "missing key"} · DataForSEO{" "}
          {dfsOk ? (includeDataforseo ? "ready (on)" : "ready (off for this run)") : "unavailable"}
        </span>
      </div>

      {busy && (
        <p className="font-mono text-xs text-amber">
          Discovery running — results will appear here automatically…
          {latest ? ` (${latest.status})` : ""}
        </p>
      )}

      {latest && !busy && (
        <p className="font-mono text-[11px] text-mute">
          Last job: {latest.status}
          {latest.error ? ` — ${latest.error.slice(0, 120)}` : ""}
          {latest.item_count ? ` · ${latest.item_count} candidates` : ""}
        </p>
      )}
      {note && <p className="text-sm text-mute">{note}</p>}
      {error && <p className="font-mono text-sm text-rose-300">{error}</p>}
      {loading && <p className="text-mute">Loading…</p>}

      {!loading && (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <div className="max-h-[70vh] overflow-auto border border-line">
            <table className="w-full min-w-[720px] border-collapse text-left text-sm">
              <thead className="sticky top-0 bg-ink">
                <tr className="border-b border-line font-mono text-[10px] tracking-[0.08em] text-mute">
                  <th className="px-3 py-2 font-normal">Candidate</th>
                  <th className="px-2 py-2 font-normal">Source</th>
                  <th className="px-2 py-2 font-normal">Type</th>
                  <th className="px-2 py-2 text-right font-normal">Rel</th>
                  <th className="px-2 py-2 text-right font-normal">Nov</th>
                  <th className="px-2 py-2 font-normal">Why now</th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-8 text-mute">
                      {busy
                        ? "Still running — candidates will show up here when ready."
                        : "No discovery candidates yet. Click Run Discovery."}
                    </td>
                  </tr>
                )}
                {items.map((row) => {
                  const on = selected?.id === row.id;
                  return (
                    <tr
                      key={row.id}
                      onClick={() => setSelected(row)}
                      className={`cursor-pointer border-b border-line/70 transition ${
                        on ? "bg-amber/10" : "hover:bg-paper/5"
                      }`}
                    >
                      <td className="max-w-[280px] truncate px-3 py-2 text-paper" title={row.title}>
                        {row.title}
                      </td>
                      <td className="px-2 py-2 font-mono text-[10px] text-mute">
                        {sourceLabel(row.source_kind)}
                      </td>
                      <td className="px-2 py-2 font-mono text-[10px] uppercase text-mute">
                        {row.content_type}
                      </td>
                      <td className="px-2 py-2 text-right font-mono text-xs tabular-nums">
                        {fmtScore(row.relevance_score)}
                      </td>
                      <td className="px-2 py-2 text-right font-mono text-xs tabular-nums">
                        {fmtScore(row.novelty_score)}
                      </td>
                      <td
                        className="max-w-[200px] truncate px-2 py-2 text-xs text-mute"
                        title={row.why_now || ""}
                      >
                        {row.why_now || "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="max-h-[70vh] space-y-4 overflow-auto border border-line p-4">
            {!selected && (
              <p className="text-sm text-mute">Select a candidate for evidence and trend detail.</p>
            )}
            {selected && (
              <>
                <div>
                  <h2 className="text-lg text-paper">{selected.title}</h2>
                  <p className="mt-1 font-mono text-[10px] tracking-[0.08em] text-mute">
                    {sourceLabel(selected.source_kind)} · {selected.content_type} ·{" "}
                    {selected.phase7_status}
                  </p>
                </div>
                {selected.why_now && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Why now</h3>
                    <p className="mt-1 text-sm text-paper">{selected.why_now}</p>
                  </div>
                )}
                {selected.summary && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Summary</h3>
                    <p className="mt-1 text-sm text-paper/90">{selected.summary}</p>
                  </div>
                )}
                {selected.trend && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">
                      Trend / search
                    </h3>
                    <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[10px] text-mute">
                      {JSON.stringify(selected.trend, null, 2)}
                    </pre>
                  </div>
                )}
                <div>
                  <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Evidence</h3>
                  <ul className="mt-1 space-y-2 text-sm">
                    {(selected.evidence || []).map((ev, i) => (
                      <li
                        key={`${ev.url || ev.title || i}`}
                        className="border border-line/60 px-2 py-1.5"
                      >
                        <div className="text-paper">{ev.title || "—"}</div>
                        <div className="font-mono text-[10px] text-mute">
                          {ev.publisher || ev.provider || "—"}
                          {ev.url ? (
                            <>
                              {" · "}
                              <a
                                href={ev.url}
                                target="_blank"
                                rel="noreferrer"
                                className="text-amber"
                              >
                                link
                              </a>
                            </>
                          ) : null}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
                <button
                  type="button"
                  onClick={() => void onReject(selected.id)}
                  className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-mute hover:text-paper"
                >
                  Reject
                </button>
                <p className="text-xs text-mute">
                  Each Run Discovery replaces this list with that run’s results. Then open
                  Opportunities → Recompute to score them in Phase 7.
                </p>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
