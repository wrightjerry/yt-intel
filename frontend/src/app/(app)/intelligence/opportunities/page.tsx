"use client";

import { useCallback, useEffect, useState } from "react";
import {
  api,
  type OpportunityDetail,
  type OpportunityRow,
} from "@/lib/api";
import { PageHero } from "@/components/PageHero";
import { fmtInt } from "@/lib/format";

function fmtScore(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return n.toFixed(0);
}

function generalityLabel(g: string | null | undefined): string {
  if (!g) return "—";
  if (g === "insufficient_evidence") return "thin sample";
  if (g === "channel_specific") return "channel-specific";
  if (g === "multi_channel") return "multi-channel";
  return g;
}

function sourceOriginLabel(kind: string | null | undefined): string {
  if (!kind) return "—";
  if (kind === "demand_theme" || kind === "pattern") return "Existing Intelligence";
  if (kind === "external_youtube") return "External YouTube";
  if (kind === "dataforseo") return "DataForSEO";
  if (kind === "mixed") return "Mixed";
  return kind;
}

const SCORE_COLS: { key: keyof OpportunityRow; label: string }[] = [
  { key: "opportunity_score", label: "Opp" },
  { key: "confidence_score", label: "Conf" },
  { key: "demand_score", label: "Dem" },
  { key: "performance_score", label: "Perf" },
  { key: "supply_score", label: "Sup" },
  { key: "novelty_score", label: "Nov" },
  { key: "framework_fit", label: "Fw" },
  { key: "packaging_fit", label: "Pkg" },
  { key: "audience_gap_score", label: "Gap" },
];

export default function OpportunitiesPage() {
  const [items, setItems] = useState<OpportunityRow[]>([]);
  const [total, setTotal] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const [selected, setSelected] = useState<OpportunityDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [recomputing, setRecomputing] = useState(false);
  const [minConfidence, setMinConfidence] = useState("");
  const [gapKind, setGapKind] = useState("");
  const [weightProfile, setWeightProfile] = useState("balanced");
  const [includeMembers, setIncludeMembers] = useState(false);
  const [watchedOnly, setWatchedOnly] = useState(false);
  const [creatingProject, setCreatingProject] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    setLoading(true);
    try {
      const body = await api.opportunities({
        weight_profile: weightProfile,
        min_confidence: minConfidence ? Number(minConfidence) : undefined,
        gap_kind: gapKind || undefined,
        include_family_members: includeMembers || undefined,
        watched_only: watchedOnly || undefined,
        limit: 100,
      });
      setItems(body.items);
      setTotal(body.total);
      setNote(body.note);
      setSelected((prev) => (prev && !body.items.some((i) => i.id === prev.id) ? null : prev));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load opportunities");
    } finally {
      setLoading(false);
    }
  }, [minConfidence, gapKind, weightProfile, includeMembers, watchedOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  async function openDetail(id: string) {
    setError(null);
    try {
      const d = await api.opportunity(id, weightProfile);
      setSelected(d);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load detail");
    }
  }

  async function onRecompute() {
    setError(null);
    setRecomputing(true);
    try {
      await api.opportunitiesRecompute(weightProfile);
      setSelected(null);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Recompute failed");
    } finally {
      setRecomputing(false);
    }
  }

  async function toggleWatch(row: OpportunityRow) {
    setError(null);
    try {
      const next = !row.watched;
      await api.opportunityWatch(row.id, next);
      setItems((prev) => prev.map((i) => (i.id === row.id ? { ...i, watched: next } : i)));
      setSelected((prev) => (prev && prev.id === row.id ? { ...prev, watched: next } : prev));
      if (watchedOnly && !next) await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Watch update failed");
    }
  }

  async function createVideoProject(row: OpportunityRow) {
    setError(null);
    setCreatingProject(true);
    try {
      const project = await api.productionCreate(row.id);
      window.location.href = `/production/${project.id}`;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create video project");
      setCreatingProject(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHero
        title="Opportunities"
        description="Research suggestions from this workspace's evidence — not a publish order."
      />

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 font-mono text-[10px] tracking-[0.08em] text-mute">
          Weight profile
          <select
            value={weightProfile}
            onChange={(e) => setWeightProfile(e.target.value)}
            className="border border-line bg-ink px-2 py-1.5 text-sm text-paper"
          >
            <option value="balanced">balanced</option>
            <option value="whitespace">whitespace</option>
            <option value="growth">growth</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 font-mono text-[10px] tracking-[0.08em] text-mute">
          Min confidence
          <input
            type="number"
            min={0}
            max={100}
            value={minConfidence}
            onChange={(e) => setMinConfidence(e.target.value)}
            placeholder="any"
            className="w-24 border border-line bg-ink px-2 py-1.5 text-sm text-paper"
          />
        </label>
        <label className="flex flex-col gap-1 font-mono text-[10px] tracking-[0.08em] text-mute">
          Gap kind
          <select
            value={gapKind}
            onChange={(e) => setGapKind(e.target.value)}
            className="border border-line bg-ink px-2 py-1.5 text-sm text-paper"
          >
            <option value="">All</option>
            <option value="audience_gap">audience_gap</option>
            <option value="comment_demand_gap">comment_demand_gap</option>
            <option value="angle_gap">angle_gap</option>
            <option value="missing_info_gap">missing_info_gap</option>
            <option value="format_gap">format_gap</option>
          </select>
        </label>
        <label className="flex items-center gap-2 font-mono text-[11px] text-mute">
          <input
            type="checkbox"
            checked={includeMembers}
            onChange={(e) => setIncludeMembers(e.target.checked)}
          />
          Show family members
        </label>
        <label className="flex items-center gap-2 font-mono text-[11px] text-mute">
          <input
            type="checkbox"
            checked={watchedOnly}
            onChange={(e) => setWatchedOnly(e.target.checked)}
          />
          Watched only
        </label>
        <button
          type="button"
          onClick={() => void onRecompute()}
          disabled={recomputing}
          className="border border-amber/60 bg-amber/10 px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-amber transition hover:bg-amber/20 disabled:opacity-50"
        >
          {recomputing ? "Recomputing…" : "Recompute"}
        </button>
        <span className="font-mono text-[11px] text-mute">{fmtInt(total)} candidates</span>
      </div>

      {note && <p className="text-sm text-mute">{note}</p>}
      {error && <p className="font-mono text-sm text-rose-300">{error}</p>}
      {loading && <p className="text-mute">Loading…</p>}

      {!loading && (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <div className="max-h-[70vh] overflow-auto border border-line">
            <table className="w-full min-w-[860px] border-collapse text-left text-sm">
              <thead className="sticky top-0 bg-ink">
                <tr className="border-b border-line font-mono text-[10px] tracking-[0.08em] text-mute">
                  <th className="px-2 py-2 font-normal">★</th>
                  <th className="px-3 py-2 font-normal">Title</th>
                  <th className="px-2 py-2 font-normal">Source</th>
                  {SCORE_COLS.map((c) => (
                    <th key={c.key} className="px-2 py-2 text-right font-normal">
                      {c.label}
                    </th>
                  ))}
                  <th className="px-2 py-2 font-normal">Fam</th>
                  <th className="px-2 py-2 font-normal">Gen</th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 && (
                  <tr>
                    <td colSpan={14} className="px-3 py-8 text-mute">
                      No candidates yet. Run Recompute after Market has demand themes or multi-channel
                      frameworks — or after Discovery finds external stories.
                    </td>
                  </tr>
                )}
                {items.map((row) => {
                  const on = selected?.id === row.id;
                  return (
                    <tr
                      key={row.id}
                      onClick={() => void openDetail(row.id)}
                      className={`cursor-pointer border-b border-line/70 transition ${
                        on ? "bg-amber/10" : "hover:bg-paper/5"
                      }`}
                    >
                      <td className="px-2 py-2">
                        <button
                          type="button"
                          title={row.watched ? "Unwatch" : "Watch"}
                          onClick={(e) => {
                            e.stopPropagation();
                            void toggleWatch(row);
                          }}
                          className={`font-mono text-sm ${row.watched ? "text-amber" : "text-mute"}`}
                        >
                          {row.watched ? "★" : "☆"}
                        </button>
                      </td>
                      <td className="max-w-[260px] truncate px-3 py-2 text-paper" title={row.title}>
                        {row.title}
                        {!row.is_family_primary && (
                          <span className="ml-1 font-mono text-[9px] text-mute">member</span>
                        )}
                      </td>
                      <td className="px-2 py-2 font-mono text-[10px] text-mute">
                        {sourceOriginLabel(row.primary_source_kind)}
                      </td>
                      {SCORE_COLS.map((c) => (
                        <td key={c.key} className="px-2 py-2 text-right font-mono text-xs tabular-nums">
                          {fmtScore(row[c.key] as number | null)}
                        </td>
                      ))}
                      <td className="px-2 py-2 font-mono text-[10px] text-mute">
                        {row.family_size > 1 ? row.family_size : "—"}
                      </td>
                      <td className="px-2 py-2 font-mono text-[10px] text-mute">
                        {generalityLabel(row.generality)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="max-h-[70vh] space-y-4 overflow-auto border border-line p-4">
            {!selected && (
              <p className="text-sm text-mute">Select a row for component breakdown and evidence.</p>
            )}
            {selected && (
              <>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-lg text-paper">{selected.title}</h2>
                    <p className="mt-1 font-mono text-[10px] tracking-[0.08em] text-mute">
                      {sourceOriginLabel(selected.primary_source_kind)} ·{" "}
                      {selected.primary_source_kind} · {selected.gap_kinds.join(", ") || "—"} ·{" "}
                      {selected.channel_count} channels · n={selected.evidence_n} · profile{" "}
                      {selected.weight_profile}
                      {selected.family_size > 1 && ` · family ${selected.family_size}`}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-2">
                    <button
                      type="button"
                      onClick={() => void toggleWatch(selected)}
                      className={`font-mono text-lg ${selected.watched ? "text-amber" : "text-mute"}`}
                    >
                      {selected.watched ? "★" : "☆"}
                    </button>
                    <button
                      type="button"
                      disabled={creatingProject}
                      onClick={() => void createVideoProject(selected)}
                      className="border border-amber/50 bg-amber/10 px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
                    >
                      {creatingProject ? "Creating…" : "Create Video Project"}
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {(
                    [
                      ["Opportunity", selected.opportunity_score],
                      ["Confidence", selected.confidence_score],
                      ["Demand", selected.demand_score],
                      ["Performance", selected.performance_score],
                      ["Supply", selected.supply_score],
                      ["Saturation", selected.saturation_risk],
                      ["Momentum", selected.momentum_score],
                      ["Audience gap", selected.audience_gap_score],
                      ["Emerging", selected.emerging_signal_score],
                      ["Novelty", selected.novelty_score],
                      ["Framework fit", selected.framework_fit],
                      ["Packaging fit", selected.packaging_fit],
                      ["Evergreen", selected.evergreen_score],
                      ["Timeliness", selected.timeliness_score],
                    ] as const
                  ).map(([label, val]) => (
                    <div key={label} className="border border-line/80 px-2 py-1.5">
                      <div className="font-mono text-[9px] tracking-[0.08em] text-mute">{label}</div>
                      <div className="font-mono text-sm tabular-nums text-paper">{fmtScore(val)}</div>
                    </div>
                  ))}
                </div>

                {selected.angle_text && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Angle</h3>
                    <p className="mt-1 text-sm text-paper">{selected.angle_text}</p>
                  </div>
                )}

                {(selected.differentiation_notes?.length ?? 0) > 0 && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">
                      Differentiation
                    </h3>
                    <ul className="mt-1 list-inside list-disc space-y-1 text-sm text-paper/90">
                      {selected.differentiation_notes.map((n) => (
                        <li key={n}>{n}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {selected.negatives.length > 0 && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Negatives</h3>
                    <ul className="mt-1 list-inside list-disc space-y-1 text-sm text-rose-200/90">
                      {selected.negatives.map((n) => (
                        <li key={n}>{n}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {(selected.family_members?.length ?? 0) > 0 && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Family members</h3>
                    <ul className="mt-1 space-y-1 text-sm">
                      {selected.family_members.map((m) => (
                        <li key={m.id}>
                          <button
                            type="button"
                            className="text-left text-amber hover:underline"
                            onClick={() => void openDetail(m.id)}
                          >
                            {m.title}
                          </button>
                          <span className="ml-2 font-mono text-[10px] text-mute">
                            Opp {fmtScore(m.opportunity_score)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div>
                  <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Evidence</h3>
                  {selected.evidence.length === 0 ? (
                    <p className="mt-1 text-sm text-mute">No evidence rows.</p>
                  ) : (
                    <ul className="mt-2 max-h-40 space-y-2 overflow-auto">
                      {selected.evidence.map((e) => (
                        <li key={e.id} className="border-b border-line/50 pb-2 text-sm">
                          <span className="font-mono text-[10px] text-amber">{e.kind}</span>
                          <div className="text-paper">{e.label || e.ref_id || "—"}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {(selected.history?.length ?? 0) > 0 && (
                  <div>
                    <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Score history</h3>
                    <ul className="mt-2 max-h-36 space-y-1 overflow-auto font-mono text-[10px] text-mute">
                      {selected.history.map((h) => (
                        <li key={h.id}>
                          {new Date(h.calculated_at).toLocaleString()} · {h.weight_profile} · Opp{" "}
                          {fmtScore(
                            typeof h.scores.opportunity === "number" ? h.scores.opportunity : null
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
