"use client";

import { useEffect, useMemo, useState } from "react";
import {
  api,
  type FrameworkTitlesColumn,
  type FrameworkTitlesOut,
} from "@/lib/api";
import { fmtRatio } from "@/lib/format";

type CohortKey = "breakout" | "normal" | "under";
type FocusKind = "formula" | "mismatch";
type Focus = { cohort: CohortKey; kind: FocusKind; value?: string };
type DiffMetric = "formula" | "alignment";

const COHORT_META: { key: CohortKey; label: string }[] = [
  { key: "breakout", label: "Breakout" },
  { key: "normal", label: "Normal" },
  { key: "under", label: "Under" },
];

function pct(share: number | null | undefined): string {
  if (share == null) return "—";
  return `${Math.round(share * 100)}%`;
}

function boardInsight(board: FrameworkTitlesOut): { highlight: DiffMetric | null; caption: string | null } {
  const b = board.cohorts.breakout;
  const u = board.cohorts.under;
  if (b.n === 0 || u.n === 0) return { highlight: null, caption: null };

  type Cand = { metric: DiffMetric; score: number; caption: string };
  const cands: Cand[] = [];

  const bf = b.top_formula;
  const uf = u.top_formula;
  if (bf && uf) {
    const shareGap = Math.abs((b.top_formula_share ?? 0) - (u.top_formula_share ?? 0));
    const labelDiff = bf !== uf ? 1 : 0;
    const score = labelDiff * 1.2 + shareGap;
    if (score >= 0.25) {
      cands.push({
        metric: "formula",
        score,
        caption:
          bf !== uf
            ? `What differs: Breakout leans ${bf}, Under leans ${uf}`
            : `What differs: ${bf} share shifts across cohorts`,
      });
    }
  }

  if (b.alignment_rate != null && u.alignment_rate != null) {
    const delta = Math.abs(b.alignment_rate - u.alignment_rate);
    if (delta >= 0.15) {
      cands.push({
        metric: "alignment",
        score: delta,
        caption:
          b.alignment_rate > u.alignment_rate
            ? `What differs: Breakout titles align more often (${pct(b.alignment_rate)} vs ${pct(u.alignment_rate)})`
            : `What differs: Under titles align more often (${pct(u.alignment_rate)} vs ${pct(b.alignment_rate)})`,
      });
    }
  }

  cands.sort((a, c) => c.score - a.score);
  const top = cands[0] || null;
  return { highlight: top?.metric ?? null, caption: top?.caption ?? null };
}

export function TitlesPanel({ channelId }: { channelId: string }) {
  const [board, setBoard] = useState<FrameworkTitlesOut | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [focus, setFocus] = useState<Focus | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErr(null);
    setFocus(null);
    setBoard(null);
    api
      .frameworksTitles(channelId)
      .then((data) => {
        if (!cancelled) setBoard(data);
      })
      .catch((e) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : "Failed to load titles");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [channelId]);

  const evidence = useMemo(() => {
    if (!board || !focus) return [];
    const col = board.cohorts[focus.cohort];
    let rows = col.videos.filter((v) =>
      focus.kind === "formula" ? v.formula === focus.value : v.alignment === "mismatch"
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
      {board && (
        <p className="font-mono text-[10px] text-mute">
          {totalStructured} structured · {board.formula_version}
        </p>
      )}

      {err && <p className="text-sm text-rust">{err}</p>}
      {loading && <p className="text-sm text-mute">Loading titles…</p>}

      {!loading && board && totalStructured === 0 && (
        <p className="border border-line px-4 py-8 text-sm text-mute">
          No structured videos yet. Open Analyze and run Extract structure first.
        </p>
      )}

      {board && totalStructured > 0 && (
        <>
          {insight?.caption && (
            <p className="border border-amber/40 bg-amber/5 px-3 py-2 text-sm text-amber">{insight.caption}</p>
          )}
          <div className="grid min-w-0 gap-3 md:grid-cols-3">
            {COHORT_META.map(({ key, label }) => (
              <TitleCohortCard
                key={key}
                label={label}
                col={board.cohorts[key]}
                active={focus?.cohort === key}
                highlight={insight?.highlight ?? null}
                onFormula={() => {
                  const f = board.cohorts[key].top_formula;
                  if (f) setFocus({ cohort: key, kind: "formula", value: f });
                }}
                onMismatch={() => {
                  if (board.cohorts[key].mismatch_n > 0) {
                    setFocus({ cohort: key, kind: "mismatch" });
                  }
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
                    · {focus.kind === "formula" ? "Top formula" : "Mismatches"}{" "}
                    {focus.kind === "formula" ? (
                      <span className="text-amber">{focus.value}</span>
                    ) : null}{" "}
                    in {COHORT_META.find((c) => c.key === focus.cohort)?.label}
                  </span>
                ) : (
                  <span className="font-normal text-mute"> · click a metric on the board</span>
                )}
              </h3>
            </div>
            {!focus && (
              <p className="px-3 py-4 text-xs text-mute">Select top formula or mismatches above.</p>
            )}
            {focus && (
              <div className="max-h-[min(48vh,28rem)] overflow-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="sticky top-0 bg-ink">
                    <tr className="border-b border-line font-mono text-[10px] uppercase tracking-wider text-mute">
                      <th className="px-3 py-2">Title</th>
                      <th className="px-3 py-2">Formula</th>
                      <th className="px-3 py-2">Archetype</th>
                      <th className="px-3 py-2">Align</th>
                      <th className="px-3 py-2">Rel perf</th>
                      <th className="px-3 py-2">Bucket</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {evidence.slice(0, 25).map((v) => (
                      <tr key={v.id} className="hover:bg-paper/5">
                        <td className="max-w-xs break-words px-3 py-2 text-xs">{v.title}</td>
                        <td className="px-3 py-2 font-mono text-xs text-amber">{v.formula}</td>
                        <td className="px-3 py-2 font-mono text-xs">{v.archetype}</td>
                        <td className="px-3 py-2 font-mono text-xs">{v.alignment}</td>
                        <td className="px-3 py-2 font-mono text-xs">{fmtRatio(v.relative_performance)}</td>
                        <td className="px-3 py-2 font-mono text-[10px] text-mute">{v.performance_bucket || "—"}</td>
                      </tr>
                    ))}
                    {evidence.length === 0 && (
                      <tr>
                        <td colSpan={6} className="px-3 py-6 text-center text-xs text-mute">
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
    </div>
  );
}

function TitleCohortCard({
  label,
  col,
  active,
  highlight,
  onFormula,
  onMismatch,
}: {
  label: string;
  col: FrameworkTitlesColumn;
  active: boolean;
  highlight: DiffMetric | null;
  onFormula: () => void;
  onMismatch: () => void;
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
          <div className={`flex min-w-0 justify-between gap-2 py-0.5 ${rowClass("formula")}`}>
            <dt className="shrink-0 text-mute">
              Top formula
              {highlight === "formula" ? <span className="ml-1 text-[9px] text-amber">differs</span> : null}
            </dt>
            <dd className="min-w-0 text-right">
              <button
                type="button"
                className="break-all text-amber hover:underline"
                onClick={onFormula}
                disabled={!col.top_formula}
              >
                {col.top_formula || "—"}
              </button>
              <span className="ml-1 text-mute">{pct(col.top_formula_share)}</span>
            </dd>
          </div>
          <div className={`flex justify-between gap-2 py-0.5 ${rowClass("alignment")}`}>
            <dt className="text-mute">
              Alignment
              {highlight === "alignment" ? (
                <span className="ml-1 text-[9px] text-amber">differs</span>
              ) : null}
            </dt>
            <dd>{pct(col.alignment_rate)}</dd>
          </div>
          <div className="flex justify-between gap-2 py-0.5">
            <dt className="text-mute">Mismatches</dt>
            <dd>
              {col.mismatch_n > 0 ? (
                <button type="button" className="text-amber hover:underline" onClick={onMismatch}>
                  {col.mismatch_n}
                </button>
              ) : (
                "0"
              )}
            </dd>
          </div>
          <div className="flex justify-between gap-2 py-0.5">
            <dt className="text-mute">Median words</dt>
            <dd>{col.median_title_words != null ? col.median_title_words.toFixed(0) : "—"}</dd>
          </div>
          <div className="flex justify-between gap-2 py-0.5">
            <dt className="text-mute">Question rate</dt>
            <dd>{pct(col.question_rate)}</dd>
          </div>
        </dl>
      )}
    </div>
  );
}
