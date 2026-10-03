"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, type ChannelListItem, type Job } from "@/lib/api";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { fmtDate, fmtInt } from "@/lib/format";

function ingestSummary(job: Job): string {
  const progress = job.progress || {};
  const stage = String(progress.stage || "");
  if (job.status === "completed") {
    return `Stored ${fmtInt(job.item_count)} video${job.item_count === 1 ? "" : "s"}. Open the channel to see long-form performance.`;
  }
  if (job.status === "partially_completed") {
    return `Stored ${fmtInt(job.item_count)} videos. Some uploads could not be fetched.`;
  }
  if (job.status === "failed") {
    return "Ingest stopped. Fix the error below and try again.";
  }
  if (stage === "queued") return "Queued…";
  if (stage === "enumerate_uploads") return "Enumerating the uploads playlist…";
  if (stage === "videos.list") return "Fetching public video statistics…";
  if (stage === "metrics") return "Scoring videos against the channel median…";
  return "Working…";
}

function jobLabel(job: Job): string {
  if (job.status === "completed") return "Ingest complete";
  if (job.status === "partially_completed") return "Partially complete";
  if (job.status === "failed") return "Ingest failed";
  return "Ingesting";
}

function statusTone(status: string | null): string {
  if (!status) return "text-mute";
  if (status === "completed") return "text-moss";
  if (status === "failed") return "text-rust";
  if (status === "partially_completed") return "text-amber";
  return "text-amber";
}

export default function CompetitorsPage() {
  const [channels, setChannels] = useState<ChannelListItem[]>([]);
  const [input, setInput] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quota, setQuota] = useState<{
    used_units: number;
    remaining_estimate: number;
    daily_budget: number;
    project_used_units: number;
    project_daily_budget: number;
    project_remaining_estimate: number;
    block_reason: "workspace" | "project" | null;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [menuOpenId, setMenuOpenId] = useState<string | null>(null);
  const [menuPos, setMenuPos] = useState<{ top: number; left: number } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  async function refresh() {
    try {
      const [list, q] = await Promise.all([api.channels(), api.quota()]);
      setChannels(list);
      setQuota(q);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  useEffect(() => {
    if (!job || ["completed", "failed", "partially_completed"].includes(job.status)) {
      return;
    }
    const t = setInterval(async () => {
      const next = await api.job(job.id);
      setJob(next);
      if (["completed", "failed", "partially_completed"].includes(next.status)) {
        refresh();
      }
    }, 1500);
    return () => clearInterval(t);
  }, [job]);

  useEffect(() => {
    if (!menuOpenId) return;
    function close() {
      setMenuOpenId(null);
      setMenuPos(null);
    }
    function onPointerDown(e: PointerEvent) {
      const target = e.target as HTMLElement | null;
      if (!target) return;
      if (menuRef.current?.contains(target)) return;
      if (target.closest("[data-row-menu-trigger]")) return;
      close();
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") close();
    }
    function onReposition() {
      close();
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", onReposition);
    window.addEventListener("scroll", onReposition, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onReposition);
      window.removeEventListener("scroll", onReposition, true);
    };
  }, [menuOpenId]);

  function openRowMenu(channelId: string, anchor: HTMLElement) {
    if (menuOpenId === channelId) {
      setMenuOpenId(null);
      setMenuPos(null);
      return;
    }
    const rect = anchor.getBoundingClientRect();
    const menuWidth = 168;
    const menuHeight = 44;
    const gap = 6;
    let left = rect.right - menuWidth;
    left = Math.max(8, Math.min(left, window.innerWidth - menuWidth - 8));
    let top = rect.bottom + gap;
    if (top + menuHeight > window.innerHeight - 8) {
      top = rect.top - menuHeight - gap;
    }
    setMenuPos({ top, left });
    setMenuOpenId(channelId);
  }

  async function onAdd(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const created = await api.addChannel(input);
      setJob(created);
      setInput("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to enqueue");
    } finally {
      setBusy(false);
    }
  }

  async function onDeleteChannel(c: ChannelListItem) {
    setMenuOpenId(null);
    setMenuPos(null);
    setError(null);
    setDeletingId(c.id);
    try {
      await api.deleteChannel(c.id);
      setChannels((prev) => prev.filter((row) => row.id !== c.id));
      if (job?.channel_id === c.id) setJob(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to delete channel");
    } finally {
      setDeletingId(null);
    }
  }

  const menuChannel = menuOpenId ? channels.find((c) => c.id === menuOpenId) : null;
  const ingesting = job && !["completed", "failed", "partially_completed"].includes(job.status);
  const quotaPct =
    quota && quota.daily_budget > 0
      ? Math.min(100, Math.round((quota.used_units / quota.daily_budget) * 100))
      : 0;

  return (
    <div className="page-enter space-y-8 sm:space-y-10">
      <section className="relative overflow-hidden border border-line/90 bg-gradient-to-br from-white/[0.03] to-transparent px-4 py-4 sm:px-5 sm:py-5">
        <div
          className="pointer-events-none absolute -right-12 -top-16 h-40 w-40 rounded-full bg-amber/[0.06] blur-3xl"
          aria-hidden
        />
        <h1 className="text-2xl font-medium tracking-tight text-paper sm:text-3xl">Competitors</h1>
        <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-mute">
          Add an <span className="font-mono text-paper/90">@handle</span> or{" "}
          <span className="font-mono text-paper/90">UC…</span> ID. We pull the uploads playlist,
          store public stats, and score each video against that channel&apos;s own long-form median.
          Other tabs unlock from here: Transcripts → Frameworks; Audience comments; Thumbnails anytime
          after ingest.
        </p>

        {quota && (
          <div className="mt-4 max-w-md">
            <div className="mb-1.5 flex items-baseline justify-between gap-3 font-mono text-[10px] tracking-[0.12em] text-mute">
              <span>Workspace YouTube quota · today</span>
              <span className="text-paper/70">
                {fmtInt(quota.used_units)} / {fmtInt(quota.daily_budget)}
              </span>
            </div>
            <div className="h-1 overflow-hidden bg-line/80">
              <div
                className={`h-full transition-[width] duration-700 ease-out ${
                  quota.block_reason ? "bg-amber" : "bg-amber/80"
                }`}
                style={{ width: `${quotaPct}%` }}
              />
            </div>
            <p className="mt-1.5 font-mono text-[10px] text-mute">
              {quota.block_reason === "workspace"
                ? "Workspace daily share used · resets midnight Pacific"
                : quota.block_reason === "project"
                  ? `Shared project nearly exhausted (${fmtInt(quota.project_remaining_estimate)} left) · resets midnight Pacific`
                  : `${fmtInt(quota.remaining_estimate)} remaining of workspace share · resets midnight Pacific`}
            </p>
          </div>
        )}
      </section>

      <section className="space-y-4">
        <form
          onSubmit={onAdd}
          className="flex flex-col gap-3 border border-line bg-ink/40 p-4 sm:flex-row sm:items-end sm:gap-4 sm:p-5"
        >
          <label className="flex-1 space-y-2">
            <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-mute">
              Add channel
            </span>
            <input
              className="w-full border border-line bg-ink/80 px-3 py-2.5 font-mono text-sm text-paper outline-none transition placeholder:text-mute/45 focus:border-amber"
              placeholder="@handle  ·  UCxxxxxxxxxxxxxxxxxxxxxx"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              required
            />
          </label>
          <button
            type="submit"
            disabled={busy || Boolean(ingesting)}
            className="border border-amber bg-amber px-5 py-2.5 font-mono text-xs tracking-[0.14em] text-solid transition hover:bg-amber/90 disabled:opacity-50 sm:min-w-[8.5rem]"
          >
            {busy || ingesting ? "Ingesting…" : "Ingest"}
          </button>
        </form>

        {error && (
          <div className="border border-rust/50 bg-rust/10 px-4 py-3 text-sm text-paper" role="alert">
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-rust">
              {/limit reached/i.test(error) ? "Unable to add more" : "Unable to add channel"}
            </p>
            <p className="mt-1.5 leading-relaxed">{error}</p>
          </div>
        )}

        {job && (
          <div className="border border-line/90 bg-gradient-to-r from-amber/[0.06] to-transparent px-4 py-4 sm:px-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.14em] text-mute">
                {ingesting && (
                  <span className="h-1.5 w-1.5 animate-live-dot rounded-full bg-amber" aria-hidden />
                )}
                <span className={statusTone(job.status)}>{jobLabel(job)}</span>
              </span>
              <span className="font-mono text-[11px] text-mute">
                {fmtInt(job.item_count)} stored
                {job.skipped_count ? ` · ${fmtInt(job.skipped_count)} skipped` : ""}
              </span>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-paper/85">{ingestSummary(job)}</p>
            {job.status === "completed" && job.channel_id && (
              <a
                href={`/intelligence/channels/${job.channel_id}`}
                className="mt-3 inline-block font-mono text-xs tracking-[0.08em] text-amber transition hover:text-amber/80"
              >
                Open channel →
              </a>
            )}
            {job.error && <p className="mt-2 text-sm text-rust">{job.error}</p>}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <div className="flex items-baseline justify-between gap-3">
          <h2 className="font-mono text-[11px] uppercase tracking-[0.16em] text-mute">
            Your channels
          </h2>
          <span className="font-mono text-[11px] text-mute">{fmtInt(channels.length)} tracked</span>
        </div>

        <div className="max-h-[min(32rem,62vh)] overflow-auto border border-line">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 z-10 bg-surface font-mono text-[10px] uppercase tracking-[0.14em] text-mute shadow-[inset_0_-1px_0_0_rgb(var(--line))]">
              <tr>
                <th className="px-4 py-3">Channel</th>
                <th className="px-3 py-3">
                  Subscribers <span className="badge-fact">fact</span>
                </th>
                <th className="hidden px-3 py-3 md:table-cell">
                  Channel views <span className="badge-fact">fact</span>
                </th>
                <th className="hidden px-3 py-3 lg:table-cell">Uploads</th>
                <th className="px-3 py-3">Stored</th>
                <th className="hidden px-3 py-3 sm:table-cell">Last ingest</th>
                <th className="px-3 py-3">Status</th>
                <th className="w-10 px-2 py-3 pr-3">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {channels.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-14 text-center">
                    <p className="text-sm text-mute">No channels yet.</p>
                    <p className="mt-1 font-mono text-[11px] text-mute/70">
                      Ingest a competitor above to start the board.
                    </p>
                  </td>
                </tr>
              )}
              {channels.map((c, i) => (
                <tr
                  key={c.id}
                  className="border-t border-line/80 transition hover:bg-amber/[0.04]"
                  style={{ animationDelay: `${Math.min(i, 12) * 40}ms` }}
                >
                  <td className="px-4 py-3.5">
                    <a href={`/intelligence/channels/${c.id}`} className="flex items-center gap-3">
                      <ChannelAvatar src={c.thumbnail_url} title={c.title} size={40} />
                      <div className="min-w-0">
                        <div className="truncate font-medium text-paper">{c.title}</div>
                        <div className="truncate font-mono text-[10px] text-mute">
                          {c.youtube_channel_id}
                        </div>
                      </div>
                    </a>
                  </td>
                  <td className="px-3 py-3.5 font-mono text-paper/90">
                    {c.hidden_subscriber_count ? "—" : fmtInt(c.subscriber_count)}
                  </td>
                  <td className="hidden px-3 py-3.5 font-mono text-paper/90 md:table-cell">
                    {fmtInt(c.view_count)}
                  </td>
                  <td className="hidden px-3 py-3.5 font-mono text-mute lg:table-cell">
                    {fmtInt(c.video_count)}
                  </td>
                  <td className="px-3 py-3.5 font-mono text-paper/90">
                    {fmtInt(c.ingested_video_count)}
                  </td>
                  <td className="hidden px-3 py-3.5 font-mono text-xs text-mute sm:table-cell">
                    {fmtDate(c.last_ingested_at)}
                  </td>
                  <td className={`px-3 py-3.5 font-mono text-xs ${statusTone(c.latest_job_status)}`}>
                    {c.latest_job_status ?? "—"}
                  </td>
                  <td className="px-2 py-3.5 pr-3 text-right">
                    <button
                      type="button"
                      data-row-menu-trigger
                      aria-label={`Actions for ${c.title}`}
                      aria-haspopup="menu"
                      aria-expanded={menuOpenId === c.id}
                      disabled={deletingId === c.id}
                      onClick={(e) => openRowMenu(c.id, e.currentTarget)}
                      className="inline-flex h-8 w-8 items-center justify-center border border-transparent text-mute transition hover:border-line hover:bg-white/10 hover:text-paper disabled:opacity-40"
                    >
                      {deletingId === c.id ? "…" : "⋯"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {menuChannel &&
        menuPos &&
        createPortal(
          <div
            ref={menuRef}
            role="menu"
            style={{ top: menuPos.top, left: menuPos.left }}
            className="fixed z-[100] w-[10.5rem] border border-line bg-menu py-1 shadow-[0_12px_40px_rgba(0,0,0,0.35)]"
          >
            <button
              type="button"
              role="menuitem"
              className="block w-full px-3 py-2.5 text-left text-sm text-rust transition hover:bg-rust/15"
              onClick={() => onDeleteChannel(menuChannel)}
            >
              Delete channel
            </button>
          </div>,
          document.body
        )}
    </div>
  );
}
