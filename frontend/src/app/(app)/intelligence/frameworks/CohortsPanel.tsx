"use client";

import { useEffect, useMemo, useState } from "react";
import {
  api,
  type FrameworkCohortColumn,
  type FrameworkCohortsOut,
  type FrameworkStructureDetail,
  type FrameworkStructureListRow,
} from "@/lib/api";
import { fmtRatio, fmtTimestamp, fmtUsd } from "@/lib/format";

const FINGERPRINT_COLORS: Record<string, string> = {
  hook: "bg-amber text-solid",
  context: "bg-[#4a4638] text-paper",
  body: "bg-[#3a4a3c] text-paper",
  conflict: "bg-[#5a3a3a] text-paper",
  reveal: "bg-[#3a4a58] text-paper",
  close: "bg-[#2a2a26] text-mute",
  other: "bg-line text-mute",
};

type Mode = "board" | "compare";
type CohortKey = "breakout" | "normal" | "under";
type FocusKind = "archetype" | "device";

type Focus = { cohort: CohortKey; kind: FocusKind; value: string };

const COHORT_META: { key: CohortKey; label: string }[] = [
  { key: "breakout", label: "Breakout" },
  { key: "normal", label: "Normal" },
  { key: "under", label: "Under" },
];

function pct(share: number | null | undefined): string {
  if (share == null) return "—";
  return `${Math.round(share * 100)}%`;
}

function fmtSec(n: number | null | undefined): string {
  if (n == null) return "—";
  return `${n.toFixed(1)}s`;
}

type DiffMetric = "hook" | "archetype" | "device";

type BoardInsight = {
  showFirstStake: boolean;
  highlight: DiffMetric | null;
  caption: string | null;
};

function boardInsight(board: FrameworkCohortsOut): BoardInsight {
  const b = board.cohorts.breakout;
  const u = board.cohorts.under;
  const n = board.cohorts.normal;
  const cols = [b, n, u].filter((c) => c.n > 0);

  const stakes = cols
    .map((c) => c.median_first_stake_start)
    .filter((x): x is number => x != null);
  const maxStake = stakes.length ? Math.max(...stakes) : 0;
  const minStake = stakes.length ? Math.min(...stakes) : 0;
  // Hide when all near zero or no spread (hooks usually start at 0:00).
  const showFirstStake = maxStake >= 2 && maxStake - minStake >= 2;

  type Cand = { metric: DiffMetric; score: number; caption: string };
  const cands: Cand[] = [];

  if (b.n > 0 && u.n > 0) {
    const ba = b.top_archetype;
    const ua = u.top_archetype;
    if (ba && ua) {
      const shareGap = Math.abs((b.top_archetype_share ?? 0) - (u.top_archetype_share ?? 0));
      const labelDiff = ba !== ua ? 1 : 0;
      const score = labelDiff * 1.2 + shareGap;
      if (score >= 0.25) {
        cands.push({
          metric: "archetype",
          score,
          caption:
            ba !== ua
              ? `What differs: Breakout leans ${ba}, Under leans ${ua}`
              : `What differs: ${ba} share shifts across cohorts`,
        });
      }
    }

    const bh = b.median_hook_seconds;
    const uh = u.median_hook_seconds;
    if (bh != null && uh != null && Math.max(bh, uh) > 0) {
      const rel = Math.abs(bh - uh) / Math.max(bh, uh);
      if (rel >= 0.2) {
        cands.push({
          metric: "hook",
          score: rel,
          caption:
            bh > uh
              ? `What differs: Breakout hooks are longer (${fmtSec(bh)} vs ${fmtSec(uh)})`
              : `What differs: Under hooks are longer (${fmtSec(uh)} vs ${fmtSec(bh)})`,
        });
      }
    }

    const bd = b.top_hook_device;
    const ud = u.top_hook_device;
    if (bd && ud) {
      const shareGap = Math.abs((b.top_hook_device_share ?? 0) - (u.top_hook_device_share ?? 0));
      const labelDiff = bd !== ud ? 1 : 0;
      const score = labelDiff * 1.0 + shareGap;
      if (score >= 0.3) {
        cands.push({
          metric: "device",
          score,
          caption:
            bd !== ud
              ? `What differs: Breakout hooks favor ${bd}, Under favors ${ud}`
              : `What differs: ${bd} device share shifts across cohorts`,
        });
      }
    }
  }

  cands.sort((a, b) => b.score - a.score);
  const top = cands[0] || null;
  return {
    showFirstStake,
    highlight: top?.metric ?? null,
    caption: top?.caption ?? null,
  };
}

export function CohortsPanel({ channelId }: { channelId: string }) {
  const [mode, setMode] = useState<Mode>("board");
  const [board, setBoard] = useState<FrameworkCohortsOut | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [focus, setFocus] = useState<Focus | null>(null);

  const [structRows, setStructRows] = useState<FrameworkStructureListRow[]>([]);
  const [idA, setIdA] = useState("");
  const [idB, setIdB] = useState("");
  const [detailA, setDetailA] = useState<FrameworkStructureDetail | null>(null);
  const [detailB, setDetailB] = useState<FrameworkStructureDetail | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErr(null);
    setFocus(null);
    setBoard(null);
    api
      .frameworksCohorts(channelId)
      .then((data) => {
        if (!cancelled) setBoard(data);
      })
      .catch((e) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : "Failed to load cohorts");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [channelId]);

  useEffect(() => {
    if (mode !== "compare") return;
    let cancelled = false;
    api
      .frameworksStructureVideos(channelId)
      .then((list) => {
        if (cancelled) return;
        const structured = list.filter((r) => r.structure_status === "structured");
        setStructRows(structured);
        setIdA((prev) => prev || structured[0]?.id || "");
        setIdB((prev) => prev || structured[1]?.id || structured[0]?.id || "");
      })
      .catch(() => {
        if (!cancelled) setStructRows([]);
      });
    return () => {
      cancelled = true;
    };
  }, [channelId, mode]);

  useEffect(() => {
    if (mode !== "compare" || !idA) {
      setDetailA(null);
      return;
    }
    let cancelled = false;
    api
      .frameworksStructure(channelId, idA)
      .then((d) => {
        if (!cancelled) setDetailA(d);
      })
      .catch(() => {
        if (!cancelled) setDetailA(null);
      });
    return () => {
      cancelled = true;
    };
  }, [channelId, idA, mode]);

  useEffect(() => {
    if (mode !== "compare" || !idB) {
      setDetailB(null);
      return;
    }
    let cancelled = false;
    api
      .frameworksStructure(channelId, idB)
      .then((d) => {
        if (!cancelled) setDetailB(d);
      })
      .catch(() => {
        if (!cancelled) setDetailB(null);
      });
    return () => {
      cancelled = true;
    };
  }, [channelId, idB, mode]);

  const evidence = useMemo(() => {
    if (!board || !focus) return [];
    const col = board.cohorts[focus.cohort];
    let rows = col.videos.filter((v) =>
      focus.kind === "archetype" ? v.archetype === focus.value : v.hook_devices.includes(focus.value)
    );
    rows = [...rows].sort((a, b) => {
      const ar = a.relative_performance ?? -1;
      const br = b.relative_performance ?? -1;
      return focus.cohort === "under" ? ar - br : br - ar;
    });
    return rows;
  }, [board, focus]);

  const insight = useMemo(() => (board ? boardInsight(board) : null), [board]);

  const totalStructured = board
    ? board.cohorts.breakout.n + board.cohorts.normal.n + board.cohorts.under.n
    : 0;

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {(["board", "compare"] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setMode(m)}
            className={`border px-3 py-1.5 font-mono text-xs capitalize ${
              mode === m ? "border-amber text-amber" : "border-line text-mute hover:border-amber"
            }`}
          >
            {m}
          </button>
        ))}
        {board && (
          <span className="font-mono text-[10px] text-mute">
            {totalStructured} structured · {board.prompt_version}
          </span>
        )}
      </div>

      {err && <p className="text-sm text-rust">{err}</p>}
      {loading && <p className="text-sm text-mute">Loading cohorts…</p>}

      {!loading && board && totalStructured === 0 && (
        <p className="border border-line px-4 py-8 text-sm text-mute">
          No structured videos yet. Open Analyze and run Extract structure first.
        </p>
      )}

      {mode === "board" && board && totalStructured > 0 && (
        <>
          {insight?.caption && (
            <p className="border border-amber/40 bg-amber/5 px-3 py-2 text-sm text-amber">{insight.caption}</p>
          )}
          <div className="grid min-w-0 gap-3 md:grid-cols-3">
            {COHORT_META.map(({ key, label }) => (
              <CohortCard
                key={key}
                label={label}
                col={board.cohorts[key]}
                active={focus?.cohort === key}
                highlight={insight?.highlight ?? null}
                showFirstStake={insight?.showFirstStake ?? false}
                onArchetype={() => {
                  const a = board.cohorts[key].top_archetype;
                  if (a) setFocus({ cohort: key, kind: "archetype", value: a });
                }}
                onDevice={() => {
                  const d = board.cohorts[key].top_hook_device;
                  if (d) setFocus({ cohort: key, kind: "device", value: d });
                }}
              />
            ))}
          </div>

          <section className="min-w-0 overflow-hidden border border-line">
            <div className="border-b border-line px-3 py-2">
              <h3 className="text-sm font-medium">
                Evidence
                {focus ? (
                  <span className="font-normal text-mute">
                    {" "}
                    · {focus.kind === "archetype" ? "Top archetype" : "Top hook device"}{" "}
                    <span className="text-amber">{focus.value}</span> in{" "}
                    {COHORT_META.find((c) => c.key === focus.cohort)?.label}
                  </span>
                ) : (
                  <span className="font-normal text-mute"> · click a metric on the board</span>
                )}
              </h3>
            </div>
            {!focus && <p className="px-3 py-4 text-xs text-mute">Select top archetype or top device above.</p>}
            {focus && (
              <div className="max-h-[min(48vh,28rem)] overflow-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="sticky top-0 bg-ink">
                    <tr className="border-b border-line font-mono text-[10px] uppercase tracking-wider text-mute">
                      <th className="px-3 py-2">Title</th>
                      <th className="px-3 py-2">Rel perf</th>
                      <th className="px-3 py-2">Hook</th>
                      <th className="px-3 py-2">Archetype</th>
                      <th className="px-3 py-2">Devices</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {evidence.slice(0, 25).map((v) => (
                      <tr key={v.id} className="hover:bg-paper/5">
                        <td className="max-w-xs break-words px-3 py-2 text-xs">{v.title}</td>
                        <td className="px-3 py-2 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                        <td className="px-3 py-2 font-mono text-xs">{fmtSec(v.hook_seconds)}</td>
                        <td className="px-3 py-2 font-mono text-xs text-amber">{v.archetype}</td>
                        <td className="max-w-[12rem] break-words px-3 py-2 font-mono text-[10px] text-mute">
                          {v.hook_devices.join(", ") || "—"}
                        </td>
                      </tr>
                    ))}
                    {evidence.length === 0 && (
                      <tr>
                        <td colSpan={5} className="px-3 py-6 text-center text-xs text-mute">
                          No videos match this focus.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
                {evidence.length > 0 && (
                  <p className="border-t border-line px-3 py-2 font-mono text-[10px] text-mute">
                    Showing {Math.min(25, evidence.length)} of {evidence.length}
                  </p>
                )}
              </div>
            )}
          </section>
        </>
      )}

      {mode === "compare" && (
        <div className="min-w-0 space-y-4">
          {structRows.length === 0 && (
            <p className="border border-line px-4 py-8 text-sm text-mute">
              No structured videos to compare. Run Extract structure on Analyze first.
            </p>
          )}
          {structRows.length > 0 && (
            <>
              <div className="grid min-w-0 gap-3 md:grid-cols-2">
                <label className="min-w-0 text-xs text-mute">
                  Video A
                  <select
                    className="mt-1 w-full min-w-0 border border-line bg-ink px-2 py-2 text-sm text-paper"
                    value={idA}
                    onChange={(e) => setIdA(e.target.value)}
                  >
                    {structRows.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="min-w-0 text-xs text-mute">
                  Video B
                  <select
                    className="mt-1 w-full min-w-0 border border-line bg-ink px-2 py-2 text-sm text-paper"
                    value={idB}
                    onChange={(e) => setIdB(e.target.value)}
                  >
                    {structRows.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.title}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="grid min-w-0 gap-3 md:grid-cols-2">
                <ComparePane label="A" detail={detailA} />
                <ComparePane label="B" detail={detailB} />
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function CohortCard({
  label,
  col,
  active,
  highlight,
  showFirstStake,
  onArchetype,
  onDevice,
}: {
  label: string;
  col: FrameworkCohortColumn;
  active: boolean;
  highlight: DiffMetric | null;
  showFirstStake: boolean;
  onArchetype: () => void;
  onDevice: () => void;
}) {
  const empty = col.n === 0;
  const rowClass = (metric: DiffMetric) =>
    highlight === metric ? "rounded-sm bg-amber/10 px-1 -mx-1 ring-1 ring-amber/50" : "";

  return (
    <div
      className={`min-w-0 overflow-hidden border p-3 ${
        active ? "border-amber" : "border-line"
      } ${empty ? "opacity-50" : ""}`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-medium">{label}</h3>
        <span className="font-mono text-[10px] text-mute">n={col.n}</span>
      </div>
      {empty ? (
        <p className="mt-3 text-xs text-mute">No structured videos</p>
      ) : (
        <dl className="mt-3 space-y-2 font-mono text-[11px]">
          <div className={`flex justify-between gap-2 py-0.5 ${rowClass("hook")}`}>
            <dt className="text-mute">
              Median hook
              {highlight === "hook" ? <span className="ml-1 text-[9px] text-amber">differs</span> : null}
            </dt>
            <dd>{fmtSec(col.median_hook_seconds)}</dd>
          </div>
          <div className={`flex min-w-0 justify-between gap-2 py-0.5 ${rowClass("archetype")}`}>
            <dt className="shrink-0 text-mute">
              Top archetype
              {highlight === "archetype" ? (
                <span className="ml-1 text-[9px] text-amber">differs</span>
              ) : null}
            </dt>
            <dd className="min-w-0 text-right">
              <button
                type="button"
                className="break-all text-amber hover:underline"
                onClick={onArchetype}
                disabled={!col.top_archetype}
              >
                {col.top_archetype || "—"} {pct(col.top_archetype_share)}
              </button>
            </dd>
          </div>
          <div className={`flex min-w-0 justify-between gap-2 py-0.5 ${rowClass("device")}`}>
            <dt className="shrink-0 text-mute">
              Top hook device
              {highlight === "device" ? <span className="ml-1 text-[9px] text-amber">differs</span> : null}
            </dt>
            <dd className="min-w-0 text-right">
              <button
                type="button"
                className="break-all text-amber hover:underline"
                onClick={onDevice}
                disabled={!col.top_hook_device}
              >
                {col.top_hook_device || "—"} {pct(col.top_hook_device_share)}
              </button>
            </dd>
          </div>
          {showFirstStake && col.median_first_stake_start != null && (
            <div className="flex justify-between gap-2">
              <dt className="text-mute">Median first stake</dt>
              <dd>{fmtSec(col.median_first_stake_start)}</dd>
            </div>
          )}
        </dl>
      )}
    </div>
  );
}

function ComparePane({ label, detail }: { label: string; detail: FrameworkStructureDetail | null }) {
  if (!detail) {
    return (
      <div className="min-w-0 border border-line p-3 text-xs text-mute">
        Video {label}: select a structured video.
      </div>
    );
  }
  const sections = detail.sections || [];
  const hook = sections.find((s) => s.role === "hook");
  return (
    <div className="min-w-0 overflow-hidden border border-line p-3">
      <p className="font-mono text-[10px] text-mute">Video {label}</p>
      <h3 className="mt-1 break-words text-sm font-medium leading-snug">{detail.video.title}</h3>
      <p className="mt-1 font-mono text-[10px] text-mute">
        {fmtRatio(detail.video.relative_performance)} rel · {detail.video.performance_bucket || "—"}
      </p>
      {detail.status !== "structured" && (
        <p className="mt-3 text-xs text-mute">Status: {detail.status}</p>
      )}
      {detail.status === "structured" && sections.length > 0 && (
        <>
          <div className="mt-3 flex h-7 min-w-0 overflow-hidden border border-line">
            {sections.map((s) => {
              const w = Math.max(s.pct_duration || 4, 3);
              return (
                <div
                  key={s.section_index}
                  title={`${s.role} ${Math.round(s.pct_duration || 0)}%`}
                  className={`flex min-w-0 items-center justify-center truncate px-0.5 font-mono text-[9px] ${
                    FINGERPRINT_COLORS[s.role] || FINGERPRINT_COLORS.other
                  }`}
                  style={{ flex: `${w} 1 0%` }}
                >
                  {s.role.slice(0, 4)}
                </div>
              );
            })}
          </div>
          {detail.summary && (
            <>
              <p className="mt-3 font-mono text-[10px] uppercase tracking-wider text-mute">Archetype</p>
              <p className="mt-1 break-words text-sm text-amber">{detail.summary.archetype}</p>
              <p className="mt-1 break-words text-xs text-mute">{detail.summary.archetype_rationale}</p>
            </>
          )}
          {hook && (
            <>
              <p className="mt-3 font-mono text-[10px] uppercase tracking-wider text-mute">Hook devices</p>
              <p className="mt-1 break-words font-mono text-[11px] text-paper/80">
                {hook.devices.length ? hook.devices.join(", ") : "—"} ·{" "}
                {fmtTimestamp(hook.start_seconds)}–{fmtTimestamp(hook.end_seconds)}
              </p>
            </>
          )}
          {detail.summary && (
            <>
              <p className="mt-3 font-mono text-[10px] uppercase tracking-wider text-mute">Timing</p>
              <dl className="mt-1 space-y-1 font-mono text-[11px] text-mute">
                <div>
                  First stake:{" "}
                  {detail.summary.timing.first_stake_start != null
                    ? `${fmtTimestamp(detail.summary.timing.first_stake_start)}–${fmtTimestamp(
                        detail.summary.timing.first_stake_end || 0
                      )}`
                    : "—"}
                </div>
                <div>
                  Reveal:{" "}
                  {detail.summary.timing.reveal_start != null
                    ? `${fmtTimestamp(detail.summary.timing.reveal_start)}–${fmtTimestamp(
                        detail.summary.timing.reveal_end || 0
                      )}`
                    : "—"}
                </div>
              </dl>
              <p className="mt-3 break-words border-t border-line pt-2 font-mono text-[10px] text-mute">
                {detail.summary.model} · {fmtUsd(detail.summary.cost_usd)}
              </p>
            </>
          )}
        </>
      )}
    </div>
  );
}
