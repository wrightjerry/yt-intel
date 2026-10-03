"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  api,
  type MarketChannelCohortRow,
  type MarketDemandBoardOut,
  type MarketDemandTheme,
  type MarketMapOut,
  type MarketOverview,
  type MarketPatternBoardOut,
  type MarketPatternRow,
  type MarketVideoRow,
} from "@/lib/api";
import { PageHero } from "@/components/PageHero";
import { fmtDate, fmtInt, fmtRatio } from "@/lib/format";

type Tab = "overview" | "outliers" | "patterns" | "demand" | "map";
type PatternBoard = "frameworks" | "titles" | "thumb_archetypes" | "title_thumb_rel";

const PATTERN_BOARDS: { key: PatternBoard; label: string }[] = [
  { key: "frameworks", label: "Frameworks" },
  { key: "titles", label: "Titles" },
  { key: "thumb_archetypes", label: "Thumbs" },
  { key: "title_thumb_rel", label: "Title↔Thumb" },
];

const COHORT_OPTIONS = [
  { value: "", label: "Unassigned" },
  { value: "market_leader", label: "Market leader" },
  { value: "emerging_challenger", label: "Emerging" },
  { value: "control", label: "Control" },
] as const;

function cohortLabel(c: string | null | undefined): string {
  if (!c) return "—";
  const hit = COHORT_OPTIONS.find((o) => o.value === c);
  return hit?.label ?? c;
}

function fmtPct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${(n * 100).toFixed(0)}%`;
}

function generalityLabel(g: string | null | undefined): string {
  if (!g) return "—";
  if (g === "insufficient_evidence") return "thin sample";
  if (g === "channel_specific") return "channel-specific";
  if (g === "multi_channel") return "multi-channel";
  return g;
}

export default function MarketRoute() {
  return (
    <Suspense fallback={<p className="text-mute">Loading…</p>}>
      <MarketPage />
    </Suspense>
  );
}

function MarketPage() {
  const router = useRouter();
  const params = useSearchParams();
  const rawTab = params.get("tab") || "overview";
  const tab: Tab =
    rawTab === "outliers" ||
    rawTab === "patterns" ||
    rawTab === "demand" ||
    rawTab === "map"
      ? rawTab
      : "overview";
  const rawBoard = params.get("board") || "frameworks";
  const patternBoard: PatternBoard = PATTERN_BOARDS.some((b) => b.key === rawBoard)
    ? (rawBoard as PatternBoard)
    : "frameworks";

  const [overview, setOverview] = useState<MarketOverview | null>(null);
  const [cohorts, setCohorts] = useState<MarketChannelCohortRow[]>([]);
  const [outliers, setOutliers] = useState<MarketVideoRow[]>([]);
  const [outlierTotal, setOutlierTotal] = useState(0);
  const [patternBoardData, setPatternBoardData] = useState<MarketPatternBoardOut | null>(null);
  const [selectedPattern, setSelectedPattern] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<MarketVideoRow[]>([]);
  const [evidenceTotal, setEvidenceTotal] = useState(0);
  const [demandBoard, setDemandBoard] = useState<MarketDemandBoardOut | null>(null);
  const [selectedTheme, setSelectedTheme] = useState<MarketDemandTheme | null>(null);
  const [mapBoard, setMapBoard] = useState<MarketMapOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [minRel, setMinRel] = useState("2");
  const [cohortFilter, setCohortFilter] = useState("");
  const [preferEmerging, setPreferEmerging] = useState(false);
  const [hasStructure, setHasStructure] = useState(false);
  const [hasThumb, setHasThumb] = useState(false);
  const [channelFilter, setChannelFilter] = useState<string>("");

  function setTab(next: Tab, board?: PatternBoard) {
    const p = new URLSearchParams();
    if (next !== "overview") p.set("tab", next);
    if (next === "patterns") p.set("board", board || patternBoard);
    const qs = p.toString();
    router.replace(qs ? `/intelligence/market?${qs}` : "/intelligence/market");
  }

  const loadBase = useCallback(async () => {
    setError(null);
    try {
      const [ov, ch] = await Promise.all([api.marketOverview(), api.marketChannelCohorts()]);
      setOverview(ov);
      setCohorts(ch.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load market");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadOutliers = useCallback(async () => {
    setError(null);
    try {
      const body = await api.marketOutliers({
        min_relative_performance: Number(minRel) || 2,
        cohort: cohortFilter || undefined,
        channel_ids: channelFilter || undefined,
        prefer_emerging: preferEmerging || undefined,
        has_structure: hasStructure ? true : undefined,
        has_thumb_analysis: hasThumb ? true : undefined,
        limit: 100,
      });
      setOutliers(body.items);
      setOutlierTotal(body.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load outliers");
    }
  }, [minRel, cohortFilter, channelFilter, preferEmerging, hasStructure, hasThumb]);

  useEffect(() => {
    void loadBase();
  }, [loadBase]);

  useEffect(() => {
    if (tab === "outliers") void loadOutliers();
  }, [tab, loadOutliers]);

  const loadPatterns = useCallback(async () => {
    setError(null);
    try {
      const body = await api.marketPatterns(patternBoard);
      setPatternBoardData(body);
      setSelectedPattern(null);
      setEvidence([]);
      setEvidenceTotal(0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load patterns");
    }
  }, [patternBoard]);

  useEffect(() => {
    if (tab === "patterns") void loadPatterns();
  }, [tab, loadPatterns]);

  const loadDemand = useCallback(async () => {
    setError(null);
    try {
      const body = await api.marketDemand();
      setDemandBoard(body);
      setSelectedTheme(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load demand");
    }
  }, []);

  useEffect(() => {
    if (tab === "demand") void loadDemand();
  }, [tab, loadDemand]);

  const loadMap = useCallback(async () => {
    setError(null);
    try {
      const body = await api.marketMap();
      setMapBoard(body);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load map");
    }
  }, []);

  useEffect(() => {
    if (tab === "map") void loadMap();
  }, [tab, loadMap]);

  async function openEvidence(row: MarketPatternRow) {
    if (row.label === "_baseline") return;
    setSelectedPattern(row.label);
    setError(null);
    try {
      const body = await api.marketPatternEvidence(patternBoard, row.label);
      setEvidence(body.items);
      setEvidenceTotal(body.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load evidence");
    }
  }

  async function onCohortChange(channelId: string, cohort: string) {
    setError(null);
    try {
      const body = await api.putMarketChannelCohorts([
        { channel_id: channelId, cohort: cohort || null },
      ]);
      setCohorts(body.items);
      if (tab === "outliers") void loadOutliers();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save cohort");
    }
  }

  const chips = useMemo(() => {
    if (!overview) return [];
    return [
      { label: "Channels", value: fmtInt(overview.channels_total) },
      { label: "With structure", value: fmtInt(overview.channels_with_structure) },
      { label: "With thumbs", value: fmtInt(overview.channels_with_thumb_analysis) },
      { label: "Long-form", value: fmtInt(overview.longform_videos) },
      { label: "With perf", value: fmtInt(overview.longform_with_perf) },
      { label: "Recent 90d", value: fmtInt(overview.recent_90d) },
      { label: "Recent breakouts", value: fmtInt(overview.recent_breakouts) },
    ];
  }, [overview]);

  return (
    <div className="space-y-6">
      <PageHero
        title="Market"
        description="Cross-channel patterns in this workspace. Relative performance only — association, not causation. Not an opportunity engine."
      />

      <nav className="flex flex-wrap gap-1 border-b border-line/90">
        {(
          [
            { key: "overview" as const, label: "Overview", enabled: true },
            { key: "outliers" as const, label: "Outliers", enabled: true },
            { key: "patterns" as const, label: "Patterns", enabled: true },
            { key: "demand" as const, label: "Demand", enabled: true },
            { key: "map" as const, label: "Map", enabled: true },
          ] as const
        ).map((t) => {
          const on = t.enabled && t.key === tab;
          return (
            <button
              key={t.key}
              type="button"
              disabled={!t.enabled}
              onClick={() => t.enabled && setTab(t.key)}
              className={`relative px-3 py-2.5 font-mono text-[11px] tracking-[0.1em] transition ${
                !t.enabled
                  ? "cursor-not-allowed text-mute/40"
                  : on
                    ? "text-amber"
                    : "text-mute hover:text-paper"
              }`}
            >
              {t.label}
              {!t.enabled && <span className="ml-1 text-[9px] opacity-60">soon</span>}
              {on && <span className="absolute inset-x-3 -bottom-px h-px bg-amber" />}
            </button>
          );
        })}
      </nav>

      {error && <p className="font-mono text-sm text-rose-300">{error}</p>}
      {loading && <p className="text-mute">Loading…</p>}

      {!loading && tab === "overview" && overview && (
        <div className="space-y-8">
          <div className="flex flex-wrap gap-3">
            {chips.map((c) => (
              <div key={c.label} className="min-w-[7rem]">
                <p className="font-mono text-[10px] tracking-[0.12em] text-mute uppercase">{c.label}</p>
                <p className="mt-1 font-mono text-lg text-paper">{c.value}</p>
              </div>
            ))}
          </div>

          <p className="max-w-2xl text-sm text-mute">
            Counts reflect ingested competitors in this workspace. Patterns associated with
            breakouts are descriptive only — they do not prove what drives clicks or views.
          </p>

          <section className="space-y-3">
            <h2 className="font-mono text-[11px] tracking-[0.12em] text-mute uppercase">
              Channel cohorts
            </h2>
            <p className="text-sm text-mute">
              Your research labels for this workspace — not auto-assigned. Rough guide:{" "}
              <span className="text-paper">market leader</span> = established niche players you
              compare against; <span className="text-paper">emerging</span> = smaller / newer
              channels where breakouts may show up first;{" "}
              <span className="text-paper">control</span> = baselines you want in the mix but not
              as the main story. Leave unassigned until you decide. Used by Outliers filters only.
            </p>
            {cohorts.length === 0 ? (
              <p className="text-mute">No channels in this workspace yet.</p>
            ) : (
              <ul className="divide-y divide-line/60 border border-line/60">
                {cohorts.map((row) => (
                  <li
                    key={row.channel_id}
                    className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5"
                  >
                    <span className="text-sm text-paper">{row.title}</span>
                    <select
                      className="bg-ink border border-line/80 px-2 py-1 font-mono text-[11px] text-paper"
                      value={row.cohort ?? ""}
                      onChange={(e) => void onCohortChange(row.channel_id, e.target.value)}
                    >
                      {COHORT_OPTIONS.map((o) => (
                        <option key={o.value || "none"} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <p className="font-mono text-[10px] tracking-[0.08em] text-mute">
            taxonomy {overview.taxonomy_version} · calc {overview.calculation_version}
          </p>
        </div>
      )}

      {!loading && tab === "outliers" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1">
              <span className="font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                Min × median
              </span>
              <input
                type="number"
                step="0.1"
                min="0"
                value={minRel}
                onChange={(e) => setMinRel(e.target.value)}
                className="w-24 bg-ink border border-line/80 px-2 py-1.5 font-mono text-sm text-paper"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                Cohort
              </span>
              <select
                value={cohortFilter}
                onChange={(e) => setCohortFilter(e.target.value)}
                className="bg-ink border border-line/80 px-2 py-1.5 font-mono text-[11px] text-paper"
              >
                <option value="">All</option>
                <option value="unassigned">Unassigned</option>
                <option value="market_leader">Market leader</option>
                <option value="emerging_challenger">Emerging</option>
                <option value="control">Control</option>
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                Channel
              </span>
              <select
                value={channelFilter}
                onChange={(e) => setChannelFilter(e.target.value)}
                className="max-w-[14rem] bg-ink border border-line/80 px-2 py-1.5 font-mono text-[11px] text-paper"
              >
                <option value="">All channels</option>
                {cohorts.map((c) => (
                  <option key={c.channel_id} value={c.channel_id}>
                    {c.title}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2 pb-1.5 font-mono text-[11px] text-mute">
              <input
                type="checkbox"
                checked={preferEmerging}
                onChange={(e) => setPreferEmerging(e.target.checked)}
              />
              Prefer emerging
            </label>
            <label className="flex items-center gap-2 pb-1.5 font-mono text-[11px] text-mute">
              <input
                type="checkbox"
                checked={hasStructure}
                onChange={(e) => setHasStructure(e.target.checked)}
              />
              Has structure
            </label>
            <label className="flex items-center gap-2 pb-1.5 font-mono text-[11px] text-mute">
              <input
                type="checkbox"
                checked={hasThumb}
                onChange={(e) => setHasThumb(e.target.checked)}
              />
              Has thumb analysis
            </label>
            <button
              type="button"
              onClick={() => void loadOutliers()}
              className="border border-line/80 px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper hover:border-amber hover:text-amber"
            >
              Apply
            </button>
          </div>

          <p className="font-mono text-[11px] text-mute">
            {fmtInt(outlierTotal)} videos · sorted by relative performance
          </p>

          {outliers.length === 0 ? (
            <p className="text-mute">No outliers match these filters.</p>
          ) : (
            <div className="max-h-[min(62vh,36rem)] overflow-auto border border-line/60">
              <table className="w-full min-w-[56rem] text-left text-sm">
                <thead className="sticky top-0 z-10 bg-ink">
                  <tr className="border-b border-line/60 font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                    <th className="px-3 py-2 font-normal">Title</th>
                    <th className="px-3 py-2 font-normal">Channel</th>
                    <th className="px-3 py-2 font-normal">Cohort</th>
                    <th className="px-3 py-2 font-normal">Published</th>
                    <th className="px-3 py-2 font-normal">Rel</th>
                    <th className="px-3 py-2 font-normal">Bucket</th>
                    <th className="px-3 py-2 font-normal">Content</th>
                    <th className="px-3 py-2 font-normal">Thumb</th>
                    <th className="px-3 py-2 font-normal">Title Δ</th>
                  </tr>
                </thead>
                <tbody>
                  {outliers.map((row) => (
                    <tr key={row.video_id} className="border-b border-line/40 hover:bg-line/10">
                      <td className="max-w-[18rem] px-3 py-2">
                        <a
                          href={`/intelligence/videos/${row.video_id}`}
                          title={row.title}
                          className="block truncate text-paper hover:text-amber"
                        >
                          {row.title}
                        </a>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-mute">{row.channel_title}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-mute">
                        {cohortLabel(row.channel_cohort)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-mute">
                        {fmtDate(row.published_at)}
                      </td>
                      <td className="px-3 py-2 font-mono text-paper">
                        {fmtRatio(row.relative_performance)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-mute">
                        {row.performance_bucket ?? "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-mute">
                        {row.content_archetype ?? "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-mute">
                        {row.thumb_archetype ?? "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-mute">
                        {row.title_formula ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {overview && (
            <p className="font-mono text-[10px] tracking-[0.08em] text-mute">
              taxonomy {overview.taxonomy_version} · calc {overview.calculation_version}
            </p>
          )}
        </div>
      )}

      {!loading && tab === "patterns" && (
        <div className="space-y-4">
          <p className="max-w-2xl text-sm text-mute">
            Patterns associated with higher relative performance across this workspace. Descriptive
            only — not what to make next.
          </p>

          <nav className="flex flex-wrap gap-1">
            {PATTERN_BOARDS.map((b) => {
              const on = b.key === patternBoard;
              return (
                <button
                  key={b.key}
                  type="button"
                  onClick={() => setTab("patterns", b.key)}
                  className={`px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] border transition ${
                    on
                      ? "border-amber text-amber"
                      : "border-line/80 text-mute hover:text-paper"
                  }`}
                >
                  {b.label}
                </button>
              );
            })}
          </nav>

          {patternBoardData && (
            <>
              <p className="font-mono text-[11px] text-mute">
                {fmtInt(patternBoardData.patterns.length)} patterns · population{" "}
                {fmtInt(patternBoardData.population_n)} videos
              </p>

              <div className="max-h-[min(42vh,24rem)] overflow-auto border border-line/60">
                <table className="w-full min-w-[48rem] text-left text-sm">
                  <thead className="sticky top-0 z-10 bg-ink">
                    <tr className="border-b border-line/60 font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                      <th className="px-3 py-2 font-normal">Pattern</th>
                      <th className="px-3 py-2 font-normal">n</th>
                      <th className="px-3 py-2 font-normal">Channels</th>
                      <th className="px-3 py-2 font-normal">Median rel</th>
                      <th className="px-3 py-2 font-normal">Breakout %</th>
                      <th className="px-3 py-2 font-normal">Under %</th>
                      <th className="px-3 py-2 font-normal">+Channels</th>
                      <th className="px-3 py-2 font-normal">Generality</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="border-b border-line/40 bg-line/5 text-mute">
                      <td className="px-3 py-2 font-mono text-[11px]">Workspace baseline</td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {fmtInt(patternBoardData.baseline.n)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {fmtInt(patternBoardData.baseline.channel_count)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {fmtRatio(patternBoardData.baseline.median_relative_performance)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {fmtPct(patternBoardData.baseline.breakout_rate)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {fmtPct(patternBoardData.baseline.underperformer_rate)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">—</td>
                      <td className="px-3 py-2 font-mono text-[11px]">—</td>
                    </tr>
                    {patternBoardData.patterns.map((row) => {
                      const active = selectedPattern === row.label;
                      return (
                        <tr
                          key={row.label}
                          className={`border-b border-line/40 cursor-pointer hover:bg-line/10 ${
                            active ? "bg-amber/5" : ""
                          }`}
                          onClick={() => void openEvidence(row)}
                        >
                          <td className="px-3 py-2">
                            <span className="text-paper">{row.label}</span>
                            {row.insufficient_sample && (
                              <span className="ml-2 font-mono text-[9px] text-mute">thin</span>
                            )}
                            {row.high_concentration && (
                              <span className="ml-2 font-mono text-[9px] text-amber">
                                concentrated
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtInt(row.n)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtInt(row.channel_count)}
                          </td>
                          <td className="px-3 py-2 font-mono text-paper">
                            {fmtRatio(row.median_relative_performance)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtPct(row.breakout_rate)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtPct(row.underperformer_rate)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {row.channels_positive ?? "—"}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {generalityLabel(row.generality)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {selectedPattern && (
                <section className="space-y-2">
                  <h2 className="font-mono text-[11px] tracking-[0.12em] text-mute uppercase">
                    Evidence · {selectedPattern}
                  </h2>
                  <p className="font-mono text-[11px] text-mute">
                    Showing {fmtInt(evidence.length)} of {fmtInt(evidenceTotal)}
                  </p>
                  {evidence.length === 0 ? (
                    <p className="text-mute">No videos for this pattern.</p>
                  ) : (
                    <div className="max-h-[min(36vh,20rem)] overflow-auto border border-line/60">
                      <table className="w-full min-w-[40rem] text-left text-sm">
                        <thead className="sticky top-0 z-10 bg-ink">
                          <tr className="border-b border-line/60 font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                            <th className="px-3 py-2 font-normal">Title</th>
                            <th className="px-3 py-2 font-normal">Channel</th>
                            <th className="px-3 py-2 font-normal">Rel</th>
                            <th className="px-3 py-2 font-normal">Bucket</th>
                            <th className="px-3 py-2 font-normal">Open</th>
                          </tr>
                        </thead>
                        <tbody>
                          {evidence.map((row) => (
                            <tr
                              key={row.video_id}
                              className="border-b border-line/40 hover:bg-line/10"
                            >
                              <td className="max-w-[16rem] px-3 py-2">
                                <a
                                  href={`/intelligence/videos/${row.video_id}`}
                                  title={row.title}
                                  className="block truncate text-paper hover:text-amber"
                                >
                                  {row.title}
                                </a>
                              </td>
                              <td className="whitespace-nowrap px-3 py-2 text-mute">
                                {row.channel_title}
                              </td>
                              <td className="px-3 py-2 font-mono text-paper">
                                {fmtRatio(row.relative_performance)}
                              </td>
                              <td className="px-3 py-2 font-mono text-[11px] text-mute">
                                {row.performance_bucket ?? "—"}
                              </td>
                              <td className="px-3 py-2 font-mono text-[11px]">
                                {patternBoard === "frameworks" || patternBoard === "titles" ? (
                                  <a
                                    href={`/intelligence/frameworks?channel=${row.channel_id}&tab=structure`}
                                    className="text-mute hover:text-amber"
                                  >
                                    Frameworks
                                  </a>
                                ) : (
                                  <a
                                    href={`/intelligence/thumbnails?channel=${row.channel_id}&tab=inspect`}
                                    className="text-mute hover:text-amber"
                                  >
                                    Thumbs
                                  </a>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              )}

              <p className="font-mono text-[10px] tracking-[0.08em] text-mute">
                taxonomy {patternBoardData.taxonomy_version}
                {overview ? ` · calc ${overview.calculation_version}` : ""}
              </p>
            </>
          )}
        </div>
      )}

      {!loading && tab === "demand" && (
        <div className="space-y-4">
          <p className="max-w-2xl text-sm text-mute">
            Cross-channel audience demand themes aligned from existing comment clusters. Descriptive
            only — not what to make next.
          </p>
          {demandBoard && (
            <>
              <p className="font-mono text-[11px] text-mute">
                {fmtInt(demandBoard.theme_count)} themes · {fmtInt(demandBoard.channels_with_demand)}{" "}
                channels with demand clusters
              </p>
              <div className="max-h-[min(42vh,24rem)] overflow-auto border border-line/60">
                <table className="w-full min-w-[48rem] text-left text-sm">
                  <thead className="sticky top-0 z-10 bg-ink">
                    <tr className="border-b border-line/60 font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                      <th className="px-3 py-2 font-normal">Theme</th>
                      <th className="px-3 py-2 font-normal">Family</th>
                      <th className="px-3 py-2 font-normal">Channels</th>
                      <th className="px-3 py-2 font-normal">Comments</th>
                      <th className="px-3 py-2 font-normal">Videos</th>
                      <th className="px-3 py-2 font-normal">Generality</th>
                    </tr>
                  </thead>
                  <tbody>
                    {demandBoard.themes.map((t) => {
                      const on = selectedTheme?.theme_id === t.theme_id;
                      return (
                        <tr
                          key={t.theme_id}
                          className={`border-b border-line/40 cursor-pointer hover:bg-line/10 ${
                            on ? "bg-amber/5" : ""
                          }`}
                          onClick={() => setSelectedTheme(t)}
                        >
                          <td className="max-w-[22rem] px-3 py-2">
                            <span className="block truncate text-paper" title={t.title}>
                              {t.title}
                            </span>
                            {t.insufficient_sample && (
                              <span className="font-mono text-[9px] text-mute">thin</span>
                            )}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">{t.family}</td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtInt(t.channel_count)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtInt(t.comment_count_sum)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {fmtInt(t.video_count_sum)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-mute">
                            {generalityLabel(t.generality)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {selectedTheme && (
                <section className="space-y-2">
                  <h2 className="font-mono text-[11px] tracking-[0.12em] text-mute uppercase">
                    Evidence · clusters
                  </h2>
                  <ul className="max-h-[min(36vh,20rem)] divide-y divide-line/60 overflow-y-auto border border-line/60">
                    {selectedTheme.clusters.map((c) => (
                      <li
                        key={c.cluster_id}
                        className="flex flex-wrap items-baseline justify-between gap-2 px-3 py-2"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm text-paper" title={c.title}>
                            {c.title}
                          </p>
                          <p className="font-mono text-[11px] text-mute">
                            {c.channel_title} · {fmtInt(c.comment_count)} comments
                          </p>
                        </div>
                        <a
                          href={`/intelligence/audience?channel=${c.channel_id}&tab=demand`}
                          className="shrink-0 font-mono text-[11px] text-mute hover:text-amber"
                        >
                          Audience → Demand
                        </a>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {demandBoard.pushback.length > 0 && (
                <section className="space-y-2">
                  <h2 className="font-mono text-[11px] tracking-[0.12em] text-mute uppercase">
                    Pushback (separate)
                  </h2>
                  <p className="text-sm text-mute">
                    Not mixed into demand theme scores — listed for awareness only.
                  </p>
                  <ul className="max-h-48 divide-y divide-line/60 overflow-y-auto border border-line/60">
                    {demandBoard.pushback.slice(0, 20).map((c) => (
                      <li key={c.cluster_id} className="px-3 py-2">
                        <p className="truncate text-sm text-paper" title={c.title}>
                          {c.title}
                        </p>
                        <p className="font-mono text-[11px] text-mute">
                          {c.channel_title} · score {c.score.toFixed(0)}
                        </p>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <p className="font-mono text-[10px] tracking-[0.08em] text-mute">
                taxonomy {demandBoard.taxonomy_version}
              </p>
            </>
          )}
        </div>
      )}

      {!loading && tab === "map" && (
        <div className="space-y-4">
          <p className="max-w-2xl text-sm text-mute">
            {mapBoard?.note ||
              "Market map components — not recommendations. No opportunity ranking."}
          </p>
          {mapBoard && (
            <>
              <div className="max-h-[min(62vh,36rem)] overflow-auto border border-line/60">
                <table className="w-full min-w-[56rem] text-left text-sm">
                  <thead className="sticky top-0 z-10 bg-ink">
                    <tr className="border-b border-line/60 font-mono text-[10px] tracking-[0.1em] text-mute uppercase">
                      <th className="px-3 py-2 font-normal">Label</th>
                      <th className="px-3 py-2 font-normal">Kind</th>
                      <th className="px-3 py-2 font-normal">Demand</th>
                      <th className="px-3 py-2 font-normal">Supply</th>
                      <th className="px-3 py-2 font-normal">Performance</th>
                      <th className="px-3 py-2 font-normal">Momentum</th>
                      <th className="px-3 py-2 font-normal">Saturation</th>
                      <th className="px-3 py-2 font-normal">Channels</th>
                    </tr>
                  </thead>
                  <tbody>
                    {mapBoard.rows.map((row) => (
                      <tr key={row.row_id} className="border-b border-line/40 hover:bg-line/10">
                        <td className="max-w-[18rem] px-3 py-2">
                          <span className="block truncate text-paper" title={row.label}>
                            {row.label}
                          </span>
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">
                          {row.kind === "demand_theme" ? row.family : "framework"}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">{row.demand}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">
                          {row.supply}
                          {row.supply_n_90d != null ? ` (${row.supply_n_90d})` : ""}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">
                          {row.performance}
                          {row.performance_median != null
                            ? ` · ${fmtRatio(row.performance_median)}`
                            : ""}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">{row.momentum}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">
                          {row.saturation}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-mute">
                          {fmtInt(row.channel_count)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="font-mono text-[10px] tracking-[0.08em] text-mute">
                taxonomy {mapBoard.taxonomy_version}
              </p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
