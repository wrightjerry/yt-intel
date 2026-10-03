"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  api,
  type ThumbnailCohortColumn,
  type ThumbnailCohortsOut,
  type ThumbnailCohortVideoRow,
} from "@/lib/api";
import { fmtRatio } from "@/lib/format";

type CohortKey = "breakout" | "normal" | "under";
type FocusKind = "archetype" | "layout" | "emotion" | "title_rel" | "density" | "all";
type Focus = { cohort: CohortKey; kind: FocusKind; value?: string };

const COHORT_META: { key: CohortKey; label: string }[] = [
  { key: "breakout", label: "Breakout" },
  { key: "normal", label: "Normal" },
  { key: "under", label: "Under" },
];

function pct(share: number | null | undefined): string {
  if (share == null) return "—";
  return `${Math.round(share * 100)}%`;
}

function num(v: number | null | undefined, digits = 1): string {
  if (v == null) return "—";
  return v.toFixed(digits);
}

function boardInsight(board: ThumbnailCohortsOut): string | null {
  const b = board.cohorts.breakout;
  const u = board.cohorts.under;
  if (b.n === 0 || u.n === 0) return null;

  type Cand = { score: number; caption: string };
  const cands: Cand[] = [];

  if (b.top_archetype && u.top_archetype) {
    const gap = Math.abs((b.top_archetype_share ?? 0) - (u.top_archetype_share ?? 0));
    const labelDiff = b.top_archetype !== u.top_archetype ? 1 : 0;
    const score = labelDiff * 1.2 + gap;
    if (score >= 0.25) {
      cands.push({
        score,
        caption:
          b.top_archetype !== u.top_archetype
            ? `What differs: Breakout leans ${b.top_archetype}, Under leans ${u.top_archetype}`
            : `What differs: ${b.top_archetype} share shifts across cohorts`,
      });
    }
  }

  if (b.face_rate != null && u.face_rate != null) {
    const delta = Math.abs(b.face_rate - u.face_rate);
    if (delta >= 0.15) {
      cands.push({
        score: delta,
        caption:
          b.face_rate > u.face_rate
            ? `What differs: Breakout shows faces more often (${pct(b.face_rate)} vs ${pct(u.face_rate)})`
            : `What differs: Under shows faces more often (${pct(u.face_rate)} vs ${pct(b.face_rate)})`,
      });
    }
  }

  if (b.top_layout && u.top_layout && b.top_layout !== u.top_layout) {
    cands.push({
      score: 0.9,
      caption: `What differs: Breakout layout ${b.top_layout} vs Under ${u.top_layout}`,
    });
  }

  cands.sort((a, c) => c.score - a.score);
  return cands[0]?.caption ?? null;
}

export function CohortsPanel({ channelId }: { channelId: string }) {
  const router = useRouter();
  const [board, setBoard] = useState<ThumbnailCohortsOut | null>(null);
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
      .thumbnailsCohorts(channelId)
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

  const evidence = useMemo(() => {
    if (!board || !focus) return [] as ThumbnailCohortVideoRow[];
    const col = board.cohorts[focus.cohort];
    let rows = [...col.videos];
    if (focus.kind === "archetype" && focus.value) {
      rows = rows.filter((v) => v.primary_archetype === focus.value);
    } else if (focus.kind === "layout" && focus.value) {
      rows = rows.filter((v) => v.layout === focus.value);
    } else if (focus.kind === "emotion" && focus.value) {
      rows = rows.filter((v) => v.primary_emotion === focus.value);
    } else if (focus.kind === "title_rel" && focus.value) {
      rows = rows.filter((v) => v.title_thumb_relationship === focus.value);
    } else if (focus.kind === "density" && focus.value) {
      rows = rows.filter((v) => v.text_density === focus.value);
    }
    rows.sort((a, b) => {
      const ar = a.relative_performance ?? -1;
      const br = b.relative_performance ?? -1;
      return focus.cohort === "under" ? ar - br : br - ar;
    });
    return rows;
  }, [board, focus]);

  const insight = useMemo(() => (board ? boardInsight(board) : null), [board]);
  const total = board
    ? board.cohorts.breakout.n + board.cohorts.normal.n + board.cohorts.under.n
    : 0;

  return (
    <div className="min-w-0 space-y-4">
      <p className="text-sm text-mute">
        Association only — channel-relative performance, not CTR or causation.
      </p>
      {board && (
        <p className="font-mono text-[10px] text-mute">
          {total} analyzed in cohorts · {board.prompt_version} · {board.model}
        </p>
      )}

      {err && <p className="text-sm text-rust">{err}</p>}
      {loading && <p className="text-sm text-mute">Loading cohorts…</p>}

      {!loading && board && total === 0 && (
        <p className="border border-line px-4 py-8 text-sm text-mute">
          No analyzed thumbnails with performance buckets yet. Acquire + Analyze first.
        </p>
      )}

      {board && total > 0 && (
        <>
          {insight && (
            <p className="border border-amber/40 bg-amber/5 px-3 py-2 text-sm text-amber">{insight}</p>
          )}
          <div className="grid min-w-0 gap-3 md:grid-cols-3">
            {COHORT_META.map(({ key, label }) => (
              <ThumbCohortCard
                key={key}
                label={label}
                col={board.cohorts[key]}
                active={focus?.cohort === key}
                onFocus={(kind, value) => setFocus({ cohort: key, kind, value })}
                onShowAll={() => setFocus({ cohort: key, kind: "all" })}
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
                    · {focus.kind === "all" ? "all videos" : focus.kind}{" "}
                    {focus.value ? <span className="text-amber">{focus.value}</span> : null} in{" "}
                    {COHORT_META.find((c) => c.key === focus.cohort)?.label}
                  </span>
                ) : (
                  <span className="font-normal text-mute"> · click a metric on the board</span>
                )}
              </h3>
            </div>
            {!focus && (
              <p className="px-3 py-4 text-xs text-mute">Select a top label or Show all above.</p>
            )}
            {focus && (
              <div className="max-h-[min(48vh,28rem)] overflow-auto">
                <table className="w-full min-w-[720px] text-left text-sm">
                  <thead className="sticky top-0 bg-ink">
                    <tr className="border-b border-line font-mono text-[10px] uppercase tracking-wider text-mute">
                      <th className="px-3 py-2">Thumb</th>
                      <th className="px-3 py-2">Title</th>
                      <th className="px-3 py-2">Archetype</th>
                      <th className="px-3 py-2">Layout</th>
                      <th className="px-3 py-2">Overlap</th>
                      <th className="px-3 py-2">Rel perf</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {evidence.slice(0, 25).map((v) => (
                      <tr
                        key={v.id}
                        className="cursor-pointer hover:bg-paper/5"
                        onClick={() =>
                          router.push(
                            `/intelligence/thumbnails?channel=${encodeURIComponent(channelId)}&tab=inspect`
                          )
                        }
                      >
                        <td className="px-3 py-2">
                          {v.asset_id ? (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img
                              src={api.thumbnailAssetImageUrl(channelId, v.asset_id)}
                              alt=""
                              className="h-10 w-[72px] object-cover"
                            />
                          ) : (
                            <span className="text-mute">—</span>
                          )}
                        </td>
                        <td className="max-w-xs break-words px-3 py-2 text-xs">{v.title}</td>
                        <td className="px-3 py-2 font-mono text-xs text-amber">
                          {v.primary_archetype || "—"}
                        </td>
                        <td className="px-3 py-2 font-mono text-xs">{v.layout || "—"}</td>
                        <td className="px-3 py-2 font-mono text-xs">{pct(v.overlap_score)}</td>
                        <td className="px-3 py-2 font-mono text-xs">
                          {fmtRatio(v.relative_performance)}
                        </td>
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

function ThumbCohortCard({
  label,
  col,
  active,
  onFocus,
  onShowAll,
}: {
  label: string;
  col: ThumbnailCohortColumn;
  active: boolean;
  onFocus: (kind: FocusKind, value?: string) => void;
  onShowAll: () => void;
}) {
  const empty = col.n === 0;
  return (
    <div
      className={`min-w-0 border border-line p-3 ${active ? "border-amber" : ""} ${
        empty ? "opacity-50" : ""
      }`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-medium">{label}</h3>
        <span className="font-mono text-[10px] text-mute">n={col.n}</span>
      </div>
      {empty ? (
        <p className="mt-3 text-xs text-mute">No analyzed videos</p>
      ) : (
        <dl className="mt-3 space-y-2 font-mono text-[11px]">
          <Row label="Face" value={pct(col.face_rate)} />
          <Row label="Logo" value={pct(col.logo_rate)} />
          <Row label="Numbers" value={pct(col.number_rate)} />
          <Row label="Currency" value={pct(col.currency_rate)} />
          <Row label="Conflict" value={pct(col.conflict_rate)} />
          <Row label="Med words" value={num(col.median_text_words)} />
          <Row label="Med overlap" value={pct(col.median_overlap)} />
          <ClickRow
            label="Density"
            value={
              col.top_text_density
                ? `${col.top_text_density} (${pct(col.top_text_density_share)})`
                : "—"
            }
            onClick={() => col.top_text_density && onFocus("density", col.top_text_density)}
          />
          <ClickRow
            label="Archetype"
            value={
              col.top_archetype ? `${col.top_archetype} (${pct(col.top_archetype_share)})` : "—"
            }
            onClick={() => col.top_archetype && onFocus("archetype", col.top_archetype)}
          />
          <ClickRow
            label="Layout"
            value={col.top_layout ? `${col.top_layout} (${pct(col.top_layout_share)})` : "—"}
            onClick={() => col.top_layout && onFocus("layout", col.top_layout)}
          />
          <ClickRow
            label="Emotion"
            value={col.top_emotion ? `${col.top_emotion} (${pct(col.top_emotion_share)})` : "—"}
            onClick={() => col.top_emotion && onFocus("emotion", col.top_emotion)}
          />
          <ClickRow
            label="Title↔thumb"
            value={col.top_title_rel ? `${col.top_title_rel} (${pct(col.top_title_rel_share)})` : "—"}
            onClick={() => col.top_title_rel && onFocus("title_rel", col.top_title_rel)}
          />
          <button
            type="button"
            className="mt-2 text-[10px] text-amber hover:underline"
            onClick={onShowAll}
          >
            Show all ({col.n})
          </button>
        </dl>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-2">
      <dt className="text-mute">{label}</dt>
      <dd className="text-right text-paper">{value}</dd>
    </div>
  );
}

function ClickRow({
  label,
  value,
  onClick,
}: {
  label: string;
  value: string;
  onClick: () => void;
}) {
  return (
    <button type="button" className="flex w-full justify-between gap-2 text-left hover:text-amber" onClick={onClick}>
      <span className="text-mute">{label}</span>
      <span className="text-right text-paper">{value}</span>
    </button>
  );
}
