"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import {
  api,
  type ProductionClaim,
  type ProductionProject,
  type ProductionSource,
  type ResearchProgress,
  type ScriptBeat,
  type ScriptProgress,
  type ScriptRevision,
  type VoiceRun,
} from "@/lib/api";
import { PageHero } from "@/components/PageHero";

type Tab =
  | "overview"
  | "sources"
  | "claims"
  | "brief"
  | "architecture"
  | "script"
  | "titles"
  | "thumbs"
  | "tags"
  | "voice";

function asList(val: unknown): string[] {
  if (!Array.isArray(val)) return [];
  return val.map((x) => (typeof x === "string" ? x : JSON.stringify(x))).filter(Boolean);
}

/** Ordered 8A research stages → approximate completion (worker updates stage as it advances). */
const RESEARCH_STAGE_PCT: Record<string, number> = {
  queued: 4,
  context: 12,
  sources: 28,
  claims: 42,
  freshness: 55,
  competitor: 68,
  brief: 80,
  architecture: 90,
  creative: 90,
  done: 100,
  failed: 100,
};

const SCRIPT_STAGE_PCT: Record<string, number> = {
  queued: 3,
  architect: 10,
  beats: 22,
  chapters: 35,
  titles: 45,
  story_edit: 55,
  retention_edit: 62,
  critic: 70,
  revise: 78,
  claim_check: 85,
  originality: 90,
  voice_rhythm: 94,
  duration: 97,
  load: 15,
  editorial: 50,
  normalize: 75,
  done: 100,
  failed: 100,
};

function stagePercent(stage: string | undefined, map: Record<string, number>, fallback = 8): number {
  if (!stage) return fallback;
  return map[stage] ?? fallback;
}

function JobProgressBar({
  label,
  stage,
  percent,
  detail,
  failed,
}: {
  label: string;
  stage?: string;
  percent: number;
  detail?: string;
  failed?: boolean;
}) {
  const pct = Math.max(0, Math.min(100, Math.round(percent)));
  const barClass = failed
    ? "bg-rose-500"
    : pct >= 100
      ? "bg-amber"
      : "bg-amber animate-pulse";
  return (
    <div className="w-full border border-amber/50 bg-ink/40 px-3 py-2.5 space-y-2" role="status">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className={`font-mono text-[10px] ${failed ? "text-rose-300" : "text-amber"}`}>
          {label}
        </p>
        <p className="font-mono text-[10px] text-mute tabular-nums">{pct}%</p>
      </div>
      <div
        className="h-1.5 w-full overflow-hidden border border-line/80 bg-ink"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        aria-label={label}
      >
        <div
          className={`h-full transition-[width] duration-500 ease-out ${barClass}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      {(stage || detail) && (
        <p className="font-mono text-[10px] text-mute">
          {stage ? <>Stage: {stage}</> : null}
          {stage && detail ? " · " : null}
          {detail}
        </p>
      )}
      {pct < 100 && !failed && (
        <p className="font-mono text-[10px] text-mute/80">
          Bar advances when the worker reports a new stage. If it sits still for several minutes,
          check the worker / API keys.
        </p>
      )}
    </div>
  );
}

function briefField(brief: Record<string, unknown> | null, key: string): string {
  if (!brief) return "—";
  const v = brief[key];
  if (v == null) return "—";
  if (typeof v === "string") return v || "—";
  if (Array.isArray(v)) return v.map(String).join("; ") || "—";
  return String(v);
}

function scriptUnlocked(project: ProductionProject | null): boolean {
  if (!project) return false;
  const s = project.status;
  return (
    s === "approved_for_script" ||
    s === "scripting" ||
    s === "script_ready" ||
    s === "script_approved" ||
    s === "voicing" ||
    s === "voice_ready" ||
    s === "voice_approved" ||
    // Legacy Phase 8D statuses
    s === "assembling" ||
    s === "assemble_ready" ||
    s === "assemble_approved" ||
    project.script_status === "ready" ||
    project.script_status === "approved" ||
    project.script_status === "generating"
  );
}

function voiceUnlocked(project: ProductionProject | null): boolean {
  if (!project) return false;
  const s = project.status;
  return (
    s === "script_approved" ||
    s === "voicing" ||
    s === "voice_ready" ||
    s === "voice_approved" ||
    s === "assembling" ||
    s === "assemble_ready" ||
    s === "assemble_approved" ||
    project.voice_status === "ready" ||
    project.voice_status === "approved" ||
    project.voice_status === "generating"
  );
}

export default function ProductionDetailPage() {
  const params = useParams();
  const id = typeof params.id === "string" ? params.id : "";
  const [project, setProject] = useState<ProductionProject | null>(null);
  const [sources, setSources] = useState<ProductionSource[]>([]);
  const [claims, setClaims] = useState<ProductionClaim[]>([]);
  const [revision, setRevision] = useState<ScriptRevision | null>(null);
  const [researchProgress, setResearchProgress] = useState<ResearchProgress | null>(null);
  const [scriptProgress, setScriptProgress] = useState<ScriptProgress | null>(null);
  const [voiceRun, setVoiceRun] = useState<VoiceRun | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [saveNote, setSaveNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [usableOnly, setUsableOnly] = useState(false);
  const [draftBeats, setDraftBeats] = useState<ScriptBeat[]>([]);
  const [revisionNotes, setRevisionNotes] = useState("");
  const [claimResearchNotes, setClaimResearchNotes] = useState("");
  const [tagDraft, setTagDraft] = useState("");
  const [descriptionDraft, setDescriptionDraft] = useState("");

  const load = useCallback(
    async (opts?: { soft?: boolean }) => {
      if (!id) return;
      const soft = Boolean(opts?.soft);
      setError(null);
      if (!soft) setLoading(true);
      try {
        const [p, s, c] = await Promise.all([
          api.productionProject(id),
          api.productionSources(id),
          api.productionClaims(id, usableOnly),
        ]);
        setProject(p);
        setSources(s);
        setClaims(c);
        const backfillRunning =
          (p.metadata_json as { claim_backfill_status?: string } | undefined)
            ?.claim_backfill_status === "running";
        const researchRunning =
          p.research_status === "running" ||
          p.research_status === "pending" ||
          p.status === "researching" ||
          p.freshness_status === "running" ||
          backfillRunning;
        if (researchRunning) {
          try {
            const rp = await api.productionResearchProgress(id);
            setResearchProgress(rp);
          } catch {
            setResearchProgress(null);
          }
        } else {
          setResearchProgress(null);
        }
        if (scriptUnlocked(p)) {
          try {
            const rev = await api.productionScript(id);
            setRevision(rev);
            if (rev?.beats_json) setDraftBeats(rev.beats_json);
          } catch {
            setRevision(null);
          }
          if (p.script_status === "generating" || p.status === "scripting") {
            try {
              const sp = await api.productionScriptProgress(id);
              setScriptProgress(sp);
            } catch {
              setScriptProgress(null);
            }
          } else {
            setScriptProgress(null);
          }
        }
        if (voiceUnlocked(p)) {
          try {
            const v = await api.productionVoice(id);
            setVoiceRun(v);
          } catch {
            setVoiceRun(null);
          }
        }
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load project");
      } finally {
        if (!soft) setLoading(false);
      }
    },
    [id, usableOnly]
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!revision) {
      setTagDraft("");
      setDescriptionDraft("");
      return;
    }
    const yt = (revision.script_pipeline_json as { youtube?: { tags?: string[]; description?: string } })
      ?.youtube;
    setTagDraft((yt?.tags || []).join("\n"));
    setDescriptionDraft(yt?.description || "");
  }, [revision?.id, revision?.revision_number]);

  useEffect(() => {
    if (!project) return;
    const backfillRunning =
      (project.metadata_json as { claim_backfill_status?: string } | undefined)
        ?.claim_backfill_status === "running";
    const running =
      project.research_status === "running" ||
      project.research_status === "pending" ||
      project.status === "researching" ||
      project.freshness_status === "running" ||
      backfillRunning ||
      project.script_status === "generating" ||
      project.status === "scripting" ||
      project.voice_status === "generating" ||
      project.status === "voicing";
    if (!running) return;
    const t = setInterval(() => void load({ soft: true }), 2000);
    return () => clearInterval(t);
  }, [project, load]);

  async function onResearch() {
    setBusy(true);
    setError(null);
    try {
      const out = await api.productionResearch(id);
      setProject(out.project);
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Research enqueue failed");
    } finally {
      setBusy(false);
    }
  }

  async function onApproveForScript() {
    setBusy(true);
    setError(null);
    try {
      const p = await api.productionApproveScript(id);
      setProject(p);
      setTab("script");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approve failed");
    } finally {
      setBusy(false);
    }
  }

  async function onGenerateScript() {
    setBusy(true);
    setError(null);
    try {
      const out = await api.productionGenerateScript(id);
      setProject(out.project);
      setTab("script");
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Script generation failed");
    } finally {
      setBusy(false);
    }
  }

  async function onReviseScript() {
    const notes = revisionNotes.trim();
    if (notes.length < 8) {
      setError("Add revision notes first (what should change).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const out = await api.productionReviseScript(id, {
        revision_notes: notes,
        base_revision_id: revision?.id ?? null,
      });
      setProject(out.project);
      setTab("script");
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Script revise failed");
    } finally {
      setBusy(false);
    }
  }

  async function onApproveScriptPackage() {
    setBusy(true);
    setError(null);
    try {
      const p = await api.productionApproveScriptPackage(id);
      setProject(p);
      setTab("voice");
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approve script failed");
    } finally {
      setBusy(false);
    }
  }

  async function onSaveBeats() {
    setBusy(true);
    setError(null);
    try {
      const rev = await api.productionPatchScript(id, { beats_json: draftBeats });
      setRevision(rev);
      setDraftBeats(rev.beats_json || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  function onDownloadScript() {
    const beats = draftBeats.length ? draftBeats : revision?.beats_json || [];
    if (!beats.length) {
      setError("No script beats to download");
      return;
    }
    const title = project?.title_snapshot || "script";
    const revLabel = revision ? `Rev ${revision.revision_number}` : "draft";
    const status = revision?.status || "unknown";
    const words = revision?.word_count ?? beats.reduce((n, b) => n + (b.narration || "").split(/\s+/).filter(Boolean).length, 0);
    const secs = revision?.approx_duration_seconds ?? beats.reduce((n, b) => n + (b.approx_seconds || 0), 0);
    const lines: string[] = [
      title,
      `${revLabel} · ${status} · ~${secs}s · ${words} words`,
      `${beats.length} beats`,
      "",
      "=".repeat(60),
      "",
    ];
    beats.forEach((b, i) => {
      const meta = [
        b.beat_role || "beat",
        b.chapter_title || null,
        b.approx_seconds != null ? `~${b.approx_seconds}s` : null,
        (b.claim_ids?.length ?? 0) > 0 ? `claims ${b.claim_ids!.length}` : null,
      ]
        .filter(Boolean)
        .join(" · ");
      lines.push(`BEAT ${i + 1} / ${beats.length}`);
      lines.push(meta);
      lines.push("-".repeat(40));
      lines.push((b.narration || "").trim() || "(empty)");
      lines.push("");
    });
    const fullNarration = beats
      .map((b) => (b.narration || "").trim())
      .filter(Boolean)
      .join("\n\n");
    lines.push("=".repeat(60));
    lines.push("FULL NARRATION (continuous)");
    lines.push("=".repeat(60));
    lines.push("");
    lines.push(fullNarration);

    const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safe = title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 60);
    a.href = url;
    a.download = `${safe || "script"}-r${revision?.revision_number ?? "draft"}.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function onSelectTitle(index: number) {
    setError(null);
    setSaveNote(null);
    try {
      const rev = await api.productionPatchScript(id, { selected_title_index: index });
      setRevision(rev);
      setSaveNote("Title selection saved");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Select failed");
    }
  }

  async function onSelectThumb(index: number) {
    setError(null);
    setSaveNote(null);
    try {
      const rev = await api.productionPatchScript(id, { selected_thumb_index: index });
      setRevision(rev);
      setSaveNote("Thumbnail selection saved");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Select failed");
    }
  }

  async function onGenerateVoice() {
    setBusy(true);
    setError(null);
    try {
      const out = await api.productionGenerateVoice(id);
      setProject(out.project);
      setTab("voice");
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Voice generation failed");
    } finally {
      setBusy(false);
    }
  }

  async function onApproveVoice() {
    setBusy(true);
    setError(null);
    try {
      const p = await api.productionApproveVoice(id);
      setProject(p);
      setTab("voice");
      setSaveNote("Voice approved — production package complete through 8C.");
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approve voice failed");
    } finally {
      setBusy(false);
    }
  }

  async function onGenerateTags() {
    setBusy(true);
    setError(null);
    try {
      const rev = await api.productionGenerateTags(id);
      setRevision(rev);
      const yt = (rev.script_pipeline_json as { youtube?: { tags?: string[]; description?: string } })
        ?.youtube;
      setTagDraft((yt?.tags || []).join("\n"));
      setDescriptionDraft(yt?.description || "");
      setSaveNote("Tags generated from research + opportunity context.");
      setTab("tags");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Tag generation failed");
    } finally {
      setBusy(false);
    }
  }

  async function onSaveTags() {
    setBusy(true);
    setError(null);
    try {
      const tags = tagDraft
        .split(/[\n,]/)
        .map((t) => t.trim())
        .filter(Boolean);
      const rev = await api.productionSaveTags(id, {
        tags,
        description: descriptionDraft.trim() || null,
      });
      setRevision(rev);
      setSaveNote("Tags saved on active script revision.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save tags failed");
    } finally {
      setBusy(false);
    }
  }

  async function onDisableClaim(claimId: string) {
    setError(null);
    try {
      await api.productionDisableClaim(id, claimId);
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Disable failed");
    }
  }

  async function onRejectClaim(claimId: string) {
    setError(null);
    try {
      await api.productionRejectClaim(id, claimId, {
        reason: "Rejected by editor — incorrect or insufficient support for script use.",
      });
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reject failed");
    }
  }

  async function onClaimResearchRequest() {
    const notes = claimResearchNotes.trim();
    if (notes.length < 12) {
      setError("Add specific factual research questions (at least a short sentence).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const out = await api.productionClaimResearchRequest(id, { research_notes: notes });
      setProject(out.project);
      setSaveNote(out.note);
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Claim research request failed");
    } finally {
      setBusy(false);
    }
  }

  async function onRevalidateClaims() {
    setBusy(true);
    setError(null);
    try {
      const out = await api.productionRevalidateClaims(id);
      setProject(out.project);
      await load({ soft: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Revalidate failed");
    } finally {
      setBusy(false);
    }
  }

  const brief = project?.creative_brief_json ?? null;
  const story = project?.story_architecture_json ?? null;
  const competitor = project?.competitor_analysis_json ?? null;
  const chapters = Array.isArray(story?.chapters) ? (story!.chapters as Record<string, unknown>[]) : [];
  const unlocked8b = scriptUnlocked(project);
  const unlocked8c = voiceUnlocked(project);
  const stage8cActive = unlocked8c && tab === "voice";
  const stage8bActive =
    unlocked8b &&
    !stage8cActive &&
    (tab === "script" || tab === "titles" || tab === "thumbs" || tab === "tags");
  const stage8aActive = !stage8bActive && !stage8cActive;

  function goStage(stage: "8a" | "8b" | "8c") {
    if (stage === "8a") {
      setTab("overview");
      return;
    }
    if (stage === "8b") {
      if (!unlocked8b) {
        setError("Approve for Script first to unlock 8B.");
        return;
      }
      setError(null);
      setTab("script");
      return;
    }
    if (!unlocked8c) {
      setError("Approve Script first to unlock 8C.");
      return;
    }
    setError(null);
    setTab("voice");
  }

  const researchTabs = [
    ["overview", "Overview"],
    ["sources", `Sources (${sources.length})`],
    ["claims", `Claims (${claims.length})`],
    ["brief", "Brief"],
    ["architecture", "Architecture"],
  ] as const;

  const publishTags = Array.isArray(
    (revision?.script_pipeline_json as { youtube?: { tags?: string[] } } | undefined)?.youtube
      ?.tags
  )
    ? ((revision?.script_pipeline_json as { youtube?: { tags?: string[] } }).youtube?.tags as string[])
    : [];
  const publishDescription =
    String(
      (revision?.script_pipeline_json as { youtube?: { description?: string } } | undefined)?.youtube
        ?.description || ""
    ) || "";

  const scriptTabs = [
    ["script", `Script${revision ? ` (r${revision.revision_number})` : ""}`],
    ["titles", `Titles (${revision?.title_options_json?.length ?? 0})`],
    ["thumbs", `Thumbs (${revision?.thumbnail_concepts_json?.length ?? 0})`],
    ["tags", `Tags (${publishTags.length})`],
  ] as const;

  return (
    <div className="page-enter space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <a
          href="/production"
          className="font-mono text-[10px] tracking-[0.12em] text-mute transition hover:text-amber"
        >
          ← Projects
        </a>
      </div>

      <PageHero
        title={project?.title_snapshot || "Production project"}
        description={
          project
            ? `${
                (project.metadata_json as { entry?: string } | undefined)?.entry === "manual"
                  ? "Manual topic · "
                  : ""
              }Status ${project.status} · research ${project.research_status} · script ${
                project.script_status || "pending"
              } · voice ${project.voice_status || "pending"}${
                project.original_angle_text ? ` · ${project.original_angle_text.slice(0, 80)}` : ""
              }`
            : "Loading project…"
        }
      />

      {project &&
        (project.metadata_json as { entry?: string; thin_external_research?: boolean } | undefined)
          ?.entry === "manual" && (
          <p className="font-mono text-[10px] tracking-[0.1em] text-amber">
            Manual topic
            {(project.metadata_json as { thin_external_research?: boolean }).thin_external_research
              ? " · thin external research — configure DataForSEO / YouTube for deeper sources"
              : ""}
          </p>
        )}

      <nav className="flex flex-wrap gap-1 border-b border-line pb-px" aria-label="Production stages">
        <button
          type="button"
          onClick={() => goStage("8a")}
          className={`px-2.5 py-1.5 font-mono text-[10px] tracking-[0.1em] transition ${
            stage8aActive ? "text-amber" : "text-mute hover:text-paper"
          }`}
        >
          8A Research
          {stage8aActive && (
            <span className="mt-1 block h-px w-full bg-amber" aria-hidden />
          )}
        </button>
        <button
          type="button"
          onClick={() => goStage("8b")}
          disabled={!unlocked8b}
          className={`px-2.5 py-1.5 font-mono text-[10px] tracking-[0.1em] transition disabled:cursor-not-allowed ${
            stage8bActive
              ? "text-amber"
              : unlocked8b
                ? "text-mute hover:text-paper"
                : "text-mute/50"
          }`}
        >
          8B Script{unlocked8b ? "" : " (soon)"}
          {stage8bActive && (
            <span className="mt-1 block h-px w-full bg-amber" aria-hidden />
          )}
        </button>
        <button
          type="button"
          onClick={() => goStage("8c")}
          disabled={!unlocked8c}
          className={`px-2.5 py-1.5 font-mono text-[10px] tracking-[0.1em] transition disabled:cursor-not-allowed ${
            stage8cActive
              ? "text-amber"
              : unlocked8c
                ? "text-mute hover:text-paper"
                : "text-mute/50"
          }`}
        >
          8C Voice{unlocked8c ? "" : " (soon)"}
          {stage8cActive && (
            <span className="mt-1 block h-px w-full bg-amber" aria-hidden />
          )}
        </button>
      </nav>

      {error && (
        <p className="border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-sm text-rose-100">
          {error}
        </p>
      )}

      {saveNote && (
        <p className="font-mono text-[11px] text-amber">{saveNote}</p>
      )}

      {project?.error && (
        <p className="border border-amber/40 bg-amber/5 px-3 py-2 text-sm text-amber">
          Last error: {project.error}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        {stage8aActive && (
          <>
            <button
              type="button"
              disabled={
                busy ||
                loading ||
                project?.research_status === "running" ||
                project?.research_status === "pending" ||
                project?.status === "researching"
              }
              onClick={() => void onResearch()}
              className="border border-amber/60 bg-amber/10 px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
            >
              {project?.research_status === "running" ||
              project?.research_status === "pending" ||
              project?.status === "researching"
                ? "Researching…"
                : "Run Research"}
            </button>
            <button
              type="button"
              disabled={
                busy ||
                project?.research_status !== "completed" ||
                project?.status === "approved_for_script" ||
                unlocked8b
              }
              onClick={() => void onApproveForScript()}
              className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
            >
              Approve for Script
            </button>
          </>
        )}
        {stage8aActive &&
          (project?.research_status === "running" ||
            project?.research_status === "pending" ||
            project?.status === "researching" ||
            project?.freshness_status === "running" ||
            (project?.metadata_json as { claim_backfill_status?: string } | undefined)
              ?.claim_backfill_status === "running" ||
            researchProgress?.running) && (
            <JobProgressBar
              label={
                researchProgress?.progress?.label ||
                ((project?.metadata_json as { claim_backfill_status?: string } | undefined)
                  ?.claim_backfill_status === "running"
                  ? "Running targeted claim research…"
                  : project?.freshness_status === "running"
                    ? "Revalidating claim freshness…"
                    : "Running 8A research…")
              }
              stage={
                researchProgress?.progress?.stage
                  ? String(researchProgress.progress.stage)
                  : project?.research_status === "pending"
                    ? "queued"
                    : undefined
              }
              percent={stagePercent(
                researchProgress?.progress?.stage
                  ? String(researchProgress.progress.stage)
                  : project?.research_status === "pending"
                    ? "queued"
                    : undefined,
                RESEARCH_STAGE_PCT,
                project?.research_status === "pending" ? 4 : 8
              )}
              detail={[
                researchProgress?.progress?.source_count != null
                  ? `sources ${String(researchProgress.progress.source_count)}`
                  : null,
                researchProgress?.progress?.claim_count != null
                  ? `claims ${String(researchProgress.progress.claim_count)}`
                  : null,
              ]
                .filter(Boolean)
                .join(" · ")}
              failed={
                researchProgress?.progress?.stage === "failed" ||
                project?.research_status === "failed"
              }
            />
          )}
        {stage8bActive && (
          <>
            <button
              type="button"
              disabled={busy || !unlocked8b}
              onClick={() => void onGenerateScript()}
              className="border border-amber/60 bg-amber/10 px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
            >
              {project?.script_status === "generating" &&
              scriptProgress?.progress?.job_type !== "revise_script"
                ? "Generating…"
                : "Generate Script"}
            </button>
            <button
              type="button"
              disabled={
                busy ||
                !revision ||
                project?.script_status === "generating" ||
                revisionNotes.trim().length < 8
              }
              onClick={() => void onReviseScript()}
              className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
            >
              {project?.script_status === "generating" &&
              scriptProgress?.progress?.job_type === "revise_script"
                ? "Revising…"
                : "Revise Script"}
            </button>
            <button
              type="button"
              disabled={busy || project?.script_status !== "ready"}
              onClick={() => void onApproveScriptPackage()}
              className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
            >
              Approve Script
            </button>
            <button
              type="button"
              disabled={!revision && draftBeats.length === 0}
              onClick={() => onDownloadScript()}
              className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
            >
              Download Script
            </button>
          </>
        )}
        {stage8cActive && (
          <>
            <button
              type="button"
              disabled={busy || !unlocked8c}
              onClick={() => void onGenerateVoice()}
              className="border border-amber/60 bg-amber/10 px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
            >
              {project?.voice_status === "generating" ? "Generating…" : "Generate Voice"}
            </button>
            <button
              type="button"
              disabled={busy || project?.voice_status !== "ready"}
              onClick={() => void onApproveVoice()}
              className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
            >
              Approve Voice
            </button>
            <button
              type="button"
              disabled={!voiceRun?.assets?.length}
              onClick={() => {
                window.location.href = api.productionVoiceZipUrl(id);
              }}
              className="border border-line px-3 py-1.5 font-mono text-[11px] tracking-[0.1em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
            >
              Download All Voice
            </button>
          </>
        )}
        {project?.metadata_json?.thin_external_research === true && stage8aActive && (
          <span className="self-center font-mono text-[10px] text-mute">
            Thin external research (internal sources only)
          </span>
        )}
      </div>

      <div className="flex flex-wrap gap-1">
        {stage8aActive &&
          researchTabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`px-3 py-1.5 font-mono text-[11px] tracking-[0.08em] transition ${
                tab === key ? "bg-ink text-amber" : "text-mute hover:text-paper"
              }`}
            >
              {label}
            </button>
          ))}
        {stage8bActive &&
          scriptTabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`px-3 py-1.5 font-mono text-[11px] tracking-[0.08em] transition ${
                tab === key ? "bg-ink text-amber" : "text-mute hover:text-paper"
              }`}
            >
              {label}
            </button>
          ))}
        {stage8cActive && (
          <button
            type="button"
            onClick={() => setTab("voice")}
            className={`px-3 py-1.5 font-mono text-[11px] tracking-[0.08em] transition ${
              tab === "voice" ? "bg-ink text-amber" : "text-mute hover:text-paper"
            }`}
          >
            Voice
            {voiceRun?.assets?.length ? ` (${voiceRun.assets.length})` : ""}
          </button>
        )}
      </div>

      {loading && <p className="text-sm text-mute">Loading…</p>}

      {!loading && tab === "overview" && project && (
        <section className="space-y-4 text-sm text-paper/90">
          <div>
            <h3 className="font-mono text-[10px] tracking-[0.1em] text-mute">Competitor / gaps</h3>
            {competitor ? (
              <ul className="mt-2 space-y-2">
                {(
                  ["already_explained", "audience_asks", "competitors_ignore", "research_gaps"] as const
                ).map((k) => {
                  const items = asList(competitor[k]);
                  if (!items.length) return null;
                  return (
                    <li key={k}>
                      <span className="font-mono text-[10px] text-mute">{k.replace(/_/g, " ")}</span>
                      <ul className="mt-1 list-inside list-disc text-paper/85">
                        {items.slice(0, 8).map((t) => (
                          <li key={t}>{t}</li>
                        ))}
                      </ul>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="mt-1 text-mute">Run research to fill competitor analysis.</p>
            )}
          </div>
        </section>
      )}

      {!loading && tab === "sources" && (
        <ul className="space-y-3">
          {sources.length === 0 && <p className="text-sm text-mute">No sources yet.</p>}
          {sources.map((s) => (
            <li key={s.id} className="border border-line/80 px-3 py-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="text-sm text-paper">{s.title}</span>
                <span className="font-mono text-[10px] text-mute">
                  {s.source_type} · {s.source_quality}
                </span>
              </div>
              {s.excerpt && (
                <p className="mt-2 line-clamp-4 text-xs leading-relaxed text-paper/75">{s.excerpt}</p>
              )}
            </li>
          ))}
        </ul>
      )}

      {!loading && tab === "claims" && (
        <div className="space-y-3">
          <div className="border border-line/80 bg-ink/30 px-3 py-2 space-y-2">
            <label className="block font-mono text-[10px] tracking-[0.08em] text-mute">
              Research request (any topic — fills Claim Ledger gaps from sources only)
            </label>
            <textarea
              value={claimResearchNotes}
              onChange={(e) => setClaimResearchNotes(e.target.value)}
              disabled={
                busy ||
                (project?.metadata_json as { claim_backfill_status?: string } | undefined)
                  ?.claim_backfill_status === "running"
              }
              rows={4}
              placeholder={
                "Ask specific factual questions. Optionally paste primary-source URLs on their own lines. Example: What share of card profits comes from revolvers? https://…"
              }
              className="w-full resize-y border border-line bg-ink px-2.5 py-2 font-mono text-[11px] text-paper placeholder:text-mute/60 focus:border-amber focus:outline-none disabled:opacity-40"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-[10px] text-mute">
                Extracts claims only from retrieved sources. Unanswerable questions stay unresolved.
              </p>
              <button
                type="button"
                disabled={
                  busy ||
                  claimResearchNotes.trim().length < 12 ||
                  (project?.metadata_json as { claim_backfill_status?: string } | undefined)
                    ?.claim_backfill_status === "running"
                }
                onClick={() => void onClaimResearchRequest()}
                className="border border-amber/60 bg-amber/10 px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
              >
                {(project?.metadata_json as { claim_backfill_status?: string } | undefined)
                  ?.claim_backfill_status === "running"
                  ? "Researching…"
                  : "Request Research"}
              </button>
            </div>
            {Array.isArray(
              (project?.freshness_report_json as { backfill?: { unresolved?: string[] } } | undefined)
                ?.backfill?.unresolved
            ) &&
              ((project?.freshness_report_json as { backfill?: { unresolved?: string[] } })
                .backfill?.unresolved?.length ?? 0) > 0 && (
                <p className="font-mono text-[10px] text-amber">
                  Unresolved:{" "}
                  {(
                    project?.freshness_report_json as { backfill?: { unresolved?: string[] } }
                  ).backfill?.unresolved
                    ?.slice(0, 4)
                    .join(" · ")}
                </p>
              )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 font-mono text-[10px] text-mute">
              <input
                type="checkbox"
                checked={usableOnly}
                onChange={(e) => setUsableOnly(e.target.checked)}
              />
              Script-usable only
            </label>
            <button
              type="button"
              disabled={busy || !claims.length}
              onClick={() => void onRevalidateClaims()}
              className="border border-amber/60 bg-amber/10 px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
            >
              {project?.freshness_status === "running" ? "Revalidating…" : "Revalidate Claims"}
            </button>
          </div>
          {project?.freshness_report_json && (
            <div className="border border-line/80 bg-ink/40 px-3 py-2 font-mono text-[10px] text-mute space-y-1">
              <p>
                Freshness:{" "}
                <span
                  className={
                    project.freshness_status === "passed" ||
                    project.freshness_report_json.gate_passed
                      ? "text-paper"
                      : "text-amber"
                  }
                >
                  {project.freshness_status === "running"
                    ? "running"
                    : project.freshness_status === "passed" ||
                        project.freshness_report_json.gate_passed
                      ? "passed"
                      : project.freshness_status === "failed" ||
                          project.freshness_report_json.gate_passed === false
                        ? "failed"
                        : project.freshness_status || "unchecked"}
                  {project.freshness_report_json.gate_passed === true && " · gate passed"}
                  {project.freshness_report_json.gate_passed === false && " · gate failed"}
                </span>
              </p>
              {Array.isArray(project.freshness_report_json.updates) &&
                project.freshness_report_json.updates.length > 0 && (
                  <p>
                    Updates: {project.freshness_report_json.updates.length} (rewritten / removed /
                    confirmed)
                  </p>
                )}
            </div>
          )}
          {claims.map((c) => (
            <div key={c.id} className="border border-line/80 px-3 py-2">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <p
                  className={
                    c.status === "rejected"
                      ? "text-sm text-mute line-through"
                      : "text-sm text-paper"
                  }
                >
                  {c.claim_text}
                </p>
                <div className="flex shrink-0 gap-2">
                  {c.status !== "rejected" && (
                    <button
                      type="button"
                      onClick={() => void onRejectClaim(c.id)}
                      className="font-mono text-[10px] text-mute hover:text-amber"
                    >
                      Reject
                    </button>
                  )}
                  {c.script_usable && (
                    <button
                      type="button"
                      onClick={() => void onDisableClaim(c.id)}
                      className="font-mono text-[10px] text-mute hover:text-amber"
                    >
                      Disable
                    </button>
                  )}
                </div>
              </div>
              <p className="mt-1 font-mono text-[10px] text-mute">
                {c.status}
                {c.confidence != null ? ` · conf ${c.confidence}` : ""} ·{" "}
                {c.script_usable ? "script-usable" : "not usable"}
                {c.freshness_class ? ` · ${c.freshness_class}` : ""}
                {c.freshness_status ? ` · freshness ${c.freshness_status}` : ""}
              </p>
              {c.freshness_notes && (
                <p className="mt-1 font-mono text-[10px] text-mute/80">{c.freshness_notes}</p>
              )}
            </div>
          ))}
        </div>
      )}

      {!loading && tab === "brief" && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {(
            [
              ["central_question", "Central question"],
              ["viewer_promise", "Viewer promise"],
              ["core_thesis", "Core thesis"],
              ["central_contradiction", "Contradiction"],
              ["financial_stakes", "Financial stakes"],
              ["human_stakes", "Human stakes"],
              ["economic_mechanism", "Mechanism"],
              ["story_framework", "Framework"],
              ["original_angle", "Original angle"],
            ] as const
          ).map(([key, label]) => (
            <div key={key} className="border border-line/70 px-3 py-2">
              <dt className="font-mono text-[10px] tracking-[0.08em] text-mute">{label}</dt>
              <dd className="mt-1 text-sm text-paper/90">{briefField(brief, key)}</dd>
            </div>
          ))}
        </dl>
      )}

      {!loading && tab === "architecture" && (
        <div className="space-y-3">
          {chapters.map((ch, i) => (
            <div key={String(ch.id ?? i)} className="border border-line/80 px-3 py-2">
              <h3 className="text-sm text-paper">{String(ch.title ?? `Chapter ${i + 1}`)}</h3>
              {ch.purpose != null && (
                <p className="mt-1 text-xs text-paper/75">{String(ch.purpose)}</p>
              )}
            </div>
          ))}
        </div>
      )}

      {!loading && tab === "script" && (
        <div className="space-y-3">
          {unlocked8b && (
            <div className="border border-line/80 bg-ink/30 px-3 py-2 space-y-2">
              <label className="block font-mono text-[10px] tracking-[0.08em] text-mute">
                Revision notes (any topic — surgical edit of the current script)
              </label>
              <textarea
                value={revisionNotes}
                onChange={(e) => setRevisionNotes(e.target.value)}
                disabled={busy || project?.script_status === "generating"}
                rows={5}
                placeholder={
                  "Example: Fix the Q2 debt composition numbers using claims only; remove the unsupported state anecdote; label any composite borrower clearly; tighten the ending around the economic mechanism — do not pad."
                }
                className="w-full resize-y border border-line bg-ink px-2.5 py-2 font-mono text-[11px] text-paper placeholder:text-mute/60 focus:border-amber focus:outline-none disabled:opacity-40"
              />
              <p className="font-mono text-[10px] text-mute">
                Generate builds a new draft. Revise applies these notes to the current revision
                without a full rebuild. Works for every project.
              </p>
            </div>
          )}
          {!revision && project?.script_status !== "generating" && (
            <p className="text-sm text-mute">
              No script yet. Click <span className="text-amber">Generate Script</span>.
            </p>
          )}
          {!revision && project?.script_status === "generating" && (
            <JobProgressBar
              label={
                scriptProgress?.progress?.label ||
                (scriptProgress?.progress?.job_type === "revise_script"
                  ? "Revising script…"
                  : "Generating long-form script (multi-pass)…")
              }
              stage={
                scriptProgress?.progress?.stage
                  ? String(scriptProgress.progress.stage)
                  : undefined
              }
              percent={stagePercent(
                scriptProgress?.progress?.stage
                  ? String(scriptProgress.progress.stage)
                  : undefined,
                SCRIPT_STAGE_PCT,
                6
              )}
              detail={
                scriptProgress?.progress?.chapter != null &&
                scriptProgress.progress.total != null
                  ? `chapter ${String(scriptProgress.progress.chapter)} / ${String(scriptProgress.progress.total)}`
                  : "Usually several minutes — bar advances per pipeline stage"
              }
              failed={scriptProgress?.progress?.stage === "failed"}
            />
          )}
          {revision && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-mono text-[10px] text-mute">
                  Rev {revision.revision_number} · {revision.status} · ~{revision.approx_duration_seconds}s ·{" "}
                  {revision.word_count} words
                  {revision.duration_report?.estimated_minutes != null && (
                    <> · ~{revision.duration_report.estimated_minutes} min</>
                  )}
                </p>
                <button
                  type="button"
                  onClick={() => onDownloadScript()}
                  className="border border-line px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-paper transition hover:border-amber hover:text-amber"
                >
                  Download Script
                </button>
              </div>
              {(revision.pipeline_summary || revision.duration_report) && (
                <div className="border border-line/80 bg-ink/40 px-3 py-2 font-mono text-[10px] text-mute space-y-1">
                  {revision.pipeline_summary && (
                    <p>
                      Long-form pipeline · {revision.pipeline_summary.beat_count ?? "?"} beats ·{" "}
                      {revision.pipeline_summary.chapter_count ?? "?"} chapters
                      {revision.pipeline_summary.recommended_duration_minutes != null && (
                        <> · target {revision.pipeline_summary.recommended_duration_minutes} min</>
                      )}
                      {revision.pipeline_summary.originality_status && (
                        <> · originality {revision.pipeline_summary.originality_status}</>
                      )}
                      {revision.pipeline_summary.critic_skipped ? " · critic skipped" : ""}
                    </p>
                  )}
                  {revision.duration_report?.flags && revision.duration_report.flags.length > 0 && (
                    <p>
                      Duration flags:{" "}
                      <span
                        className={
                          revision.duration_report.flags.includes("UNDER_TARGET")
                            ? "text-amber"
                            : revision.duration_report.flags.includes("WITHIN_RANGE")
                              ? "text-paper"
                              : "text-amber"
                        }
                      >
                        {revision.duration_report.flags.join(", ")}
                      </span>
                      {revision.duration_report.target_words != null && (
                        <> · target ~{revision.duration_report.target_words} words</>
                      )}
                    </p>
                  )}
                  {(revision.pipeline_summary?.approval_blockers?.length ?? 0) > 0 && (
                    <p className="text-amber">
                      Review blockers: {revision.pipeline_summary!.approval_blockers!.join(", ")}
                    </p>
                  )}
                  {revision.pipeline_summary?.editorial_revise && (
                    <p>
                      Editorial revise applied
                      {revision.pipeline_summary.change_log_count != null && (
                        <> · {revision.pipeline_summary.change_log_count} change(s)</>
                      )}
                    </p>
                  )}
                </div>
              )}
              {(() => {
                const ed = revision.script_pipeline_json?.editorial_revise as
                  | {
                      change_log?: Array<{
                        beat_id?: string;
                        action?: string;
                        reason?: string;
                        new_summary?: string;
                      }>;
                      unresolved_requests?: string[];
                    }
                  | undefined;
                const log = ed?.change_log;
                if (!Array.isArray(log) || log.length === 0) return null;
                return (
                  <div className="border border-line/80 bg-ink/40 px-3 py-2 space-y-1">
                    <p className="font-mono text-[10px] tracking-[0.08em] text-mute">
                      Change log
                    </p>
                    <ul className="space-y-1">
                      {log.slice(0, 24).map((row, i) => (
                        <li key={i} className="font-mono text-[10px] text-paper/80">
                          {row.beat_id ? `${row.beat_id}: ` : ""}
                          {row.action || "edit"}
                          {row.reason ? ` — ${row.reason}` : ""}
                          {row.new_summary ? ` → ${row.new_summary}` : ""}
                        </li>
                      ))}
                    </ul>
                    {Array.isArray(ed?.unresolved_requests) &&
                      ed!.unresolved_requests!.length > 0 && (
                        <p className="pt-1 font-mono text-[10px] text-amber">
                          Unresolved (needs claims/research):{" "}
                          {ed!.unresolved_requests!.join("; ")}
                        </p>
                      )}
                  </div>
                );
              })()}
              {project?.script_status === "generating" && (
                <JobProgressBar
                  label={
                    scriptProgress?.progress?.label ||
                    "Generating long-form script (multi-pass)…"
                  }
                  stage={
                    scriptProgress?.progress?.stage
                      ? String(scriptProgress.progress.stage)
                      : undefined
                  }
                  percent={stagePercent(
                    scriptProgress?.progress?.stage
                      ? String(scriptProgress.progress.stage)
                      : undefined,
                    SCRIPT_STAGE_PCT,
                    6
                  )}
                  detail={
                    scriptProgress?.progress?.chapter != null &&
                    scriptProgress.progress.total != null
                      ? `chapter ${String(scriptProgress.progress.chapter)} / ${String(scriptProgress.progress.total)}`
                      : undefined
                  }
                  failed={scriptProgress?.progress?.stage === "failed"}
                />
              )}
              {draftBeats.map((b, i) => (
                <div key={`${b.id || "beat"}-${i}`} className="border border-line/80 px-3 py-2">
                  <div className="mb-1 flex flex-wrap gap-2 font-mono text-[10px] text-mute">
                    <span>{b.beat_role || "beat"}</span>
                    {b.chapter_title && <span>· {b.chapter_title}</span>}
                    <span>· ~{b.approx_seconds ?? "?"}s</span>
                    {(b.claim_ids?.length ?? 0) > 0 && (
                      <span>· claims {b.claim_ids!.length}</span>
                    )}
                  </div>
                  <textarea
                    value={b.narration}
                    disabled={revision.status === "approved"}
                    onChange={(e) => {
                      const next = [...draftBeats];
                      next[i] = { ...b, narration: e.target.value };
                      setDraftBeats(next);
                    }}
                    rows={3}
                    className="w-full border border-line/60 bg-ink/40 px-2 py-1.5 text-sm text-paper outline-none focus:border-amber"
                  />
                </div>
              ))}
              {revision.status !== "approved" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void onSaveBeats()}
                  className="border border-line px-3 py-1.5 font-mono text-[11px] text-paper hover:border-amber hover:text-amber disabled:opacity-40"
                >
                  Save beat edits
                </button>
              )}
            </>
          )}
        </div>
      )}

      {!loading && tab === "titles" && (
        <ul className="space-y-2">
          {(revision?.title_options_json || []).map((t, i) => (
            <li key={`${t.title}-${i}`}>
              <button
                type="button"
                onClick={() => void onSelectTitle(i)}
                className={`w-full border px-3 py-2 text-left transition ${
                  revision?.selected_title_index === i
                    ? "border-amber bg-amber/10 text-paper"
                    : "border-line/80 text-paper/90 hover:border-amber/50"
                }`}
              >
                <span className="text-sm">{t.title}</span>
                {t.rationale && (
                  <span className="mt-1 block text-xs text-mute">{t.rationale}</span>
                )}
              </button>
            </li>
          ))}
          {!revision?.title_options_json?.length && (
            <p className="text-sm text-mute">Generate a script to see title options.</p>
          )}
        </ul>
      )}

      {!loading && tab === "thumbs" && (
        <ul className="space-y-2">
          {(revision?.thumbnail_concepts_json || []).map((t, i) => (
            <li key={`${t.concept}-${i}`}>
              <button
                type="button"
                onClick={() => void onSelectThumb(i)}
                className={`w-full border px-3 py-2 text-left transition ${
                  revision?.selected_thumb_index === i
                    ? "border-amber bg-amber/10 text-paper"
                    : "border-line/80 text-paper/90 hover:border-amber/50"
                }`}
              >
                <span className="text-sm">{t.concept}</span>
                {(t.text_overlay || t.mood) && (
                  <span className="mt-1 block font-mono text-[10px] text-mute">
                    {[t.text_overlay, t.mood].filter(Boolean).join(" · ")}
                  </span>
                )}
              </button>
            </li>
          ))}
          {!revision?.thumbnail_concepts_json?.length && (
            <p className="text-sm text-mute">Generate a script to see thumbnail concepts.</p>
          )}
        </ul>
      )}

      {!loading && tab === "tags" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-mono text-[10px] text-mute">
              YouTube tags + description from opportunity, research, and selected title.
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy || !revision}
                onClick={() => void onGenerateTags()}
                className="border border-amber/60 bg-amber/10 px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-amber transition hover:bg-amber/20 disabled:opacity-40"
              >
                {busy ? "Working…" : publishTags.length ? "Regenerate Tags" : "Generate Tags"}
              </button>
              <button
                type="button"
                disabled={busy || !revision || !tagDraft.trim()}
                onClick={() => void onSaveTags()}
                className="border border-line px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
              >
                Save Tags
              </button>
              <button
                type="button"
                disabled={!tagDraft.trim()}
                onClick={() => {
                  void navigator.clipboard.writeText(
                    tagDraft
                      .split(/[\n,]/)
                      .map((t) => t.trim())
                      .filter(Boolean)
                      .join(", ")
                  );
                  setSaveNote("Tags copied to clipboard.");
                }}
                className="border border-line px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
              >
                Copy Tags
              </button>
              <button
                type="button"
                disabled={!descriptionDraft.trim()}
                onClick={() => {
                  void navigator.clipboard.writeText(descriptionDraft.trim());
                  setSaveNote("Description copied to clipboard.");
                }}
                className="border border-line px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
              >
                Copy Description
              </button>
            </div>
          </div>
          {!revision && (
            <p className="text-sm text-mute">
              Generate a script first — tags attach to the active revision.
            </p>
          )}
          {revision && (
            <>
              <label className="block font-mono text-[10px] tracking-[0.08em] text-mute">
                Tags (one per line or comma-separated)
              </label>
              <textarea
                value={tagDraft}
                onChange={(e) => setTagDraft(e.target.value)}
                rows={10}
                placeholder="Generate Tags to fill from research + opportunity keywords…"
                className="w-full resize-y border border-line bg-ink px-2.5 py-2 font-mono text-[11px] text-paper placeholder:text-mute/60 focus:border-amber focus:outline-none"
              />
              <label className="block font-mono text-[10px] tracking-[0.08em] text-mute">
                Description draft (optional)
              </label>
              <textarea
                value={descriptionDraft}
                onChange={(e) => setDescriptionDraft(e.target.value)}
                rows={6}
                placeholder="Short YouTube description seeded from the brief…"
                className="w-full resize-y border border-line bg-ink px-2.5 py-2 font-mono text-[11px] text-paper placeholder:text-mute/60 focus:border-amber focus:outline-none"
              />
              {publishTags.length > 0 && (
                <p className="font-mono text-[10px] text-mute">
                  Saved on revision r{revision.revision_number}: {publishTags.length} tags
                </p>
              )}
            </>
          )}
        </div>
      )}

      {!loading && tab === "voice" && (
        <div className="space-y-4">
          {!voiceRun && (
            <p className="text-sm text-mute">
              No voice yet. Click <span className="text-amber">Generate Voice</span> after
              Approve Script. Requires <span className="font-mono text-[11px]">ELEVENLABS_*</span>{" "}
              env keys.
            </p>
          )}
          {voiceRun && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-mono text-[10px] text-mute">
                  Run {voiceRun.status} · model {voiceRun.model} · ~
                  {Math.round((voiceRun.total_duration_ms || 0) / 1000)}s ·{" "}
                  {voiceRun.assets?.length ?? 0} clips
                </p>
                <button
                  type="button"
                  disabled={!voiceRun.assets?.length}
                  onClick={() => {
                    window.location.href = api.productionVoiceZipUrl(id);
                  }}
                  className="border border-line px-2.5 py-1 font-mono text-[10px] tracking-[0.08em] text-paper transition hover:border-amber hover:text-amber disabled:opacity-40"
                >
                  Download All Voice (ZIP)
                </button>
              </div>
              {voiceRun.error && (
                <p className="border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-sm text-rose-100">
                  {voiceRun.error}
                </p>
              )}
              <ul className="space-y-3">
                {(voiceRun.assets || [])
                  .slice()
                  .sort((a, b) => a.sort_order - b.sort_order)
                  .map((a) => {
                    const tl = (voiceRun.timeline_json || []).find((t) => t.asset_id === a.id);
                    const audioUrl = api.productionVoiceAudioUrl(id, a.id);
                    return (
                      <li key={a.id} className="border border-line/80 px-3 py-2">
                        <div className="mb-2 flex flex-wrap items-center gap-2 font-mono text-[10px] text-mute">
                          <span>#{a.sort_order + 1}</span>
                          {tl?.beat_role && <span>· {tl.beat_role}</span>}
                          {tl?.chapter_title && <span>· {tl.chapter_title}</span>}
                          <span>· ~{Math.round((a.duration_ms || 0) / 1000)}s</span>
                          <a
                            href={audioUrl}
                            download={`${String(a.sort_order).padStart(3, "0")}_beat-${a.beat_id}.mp3`}
                            className="ml-auto text-mute hover:text-amber"
                          >
                            Download
                          </a>
                        </div>
                        {a.narration_snapshot && (
                          <p className="mb-2 text-xs leading-relaxed text-paper/80">
                            {a.narration_snapshot}
                          </p>
                        )}
                        <audio
                          controls
                          preload="none"
                          className="w-full max-w-xl"
                          src={audioUrl}
                        />
                      </li>
                    );
                  })}
              </ul>
            </>
          )}
        </div>
      )}


    </div>
  );
}
