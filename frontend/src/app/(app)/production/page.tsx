"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { api, type ProductionProject } from "@/lib/api";
import { PageHero } from "@/components/PageHero";

function statusLabel(status: string): string {
  if (status === "research_ready") return "Research ready";
  if (status === "approved_for_script") return "Approved for script";
  if (status === "researching") return "Researching";
  return status;
}

function isManualEntry(row: ProductionProject): boolean {
  return (row.metadata_json as { entry?: string } | undefined)?.entry === "manual";
}

export default function ProductionListPage() {
  const router = useRouter();
  const [items, setItems] = useState<ProductionProject[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openaiOk, setOpenaiOk] = useState<boolean | null>(null);
  const [model, setModel] = useState<string>("");
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState("");
  const [angle, setAngle] = useState("");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    setLoading(true);
    try {
      const [list, status] = await Promise.all([
        api.productionProjects({ limit: 100 }),
        api.productionStatus(),
      ]);
      setItems(list.items);
      setTotal(list.total);
      setOpenaiOk(status.openai_configured);
      setModel(status.model);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function onCreateFromTopic(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const t = title.trim();
    if (t.length < 8) {
      setError("Title must be at least 8 characters.");
      return;
    }
    setCreating(true);
    try {
      const project = await api.productionCreateFromTopic({
        title: t,
        angle: angle.trim() || null,
      });
      router.push(`/production/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
      setCreating(false);
    }
  }

  return (
    <div className="page-enter space-y-8">
      <PageHero
        title="Production"
        description={
          <>
            Phase 8 — research through voice. Create a project from an Opportunity, or start from
            your own topic (title + angle), then run research and approve for script.
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] tracking-[0.08em] text-mute">
        <span>Stage 8A–8C</span>
        <span aria-hidden>·</span>
        <span>
          OpenAI {openaiOk === null ? "…" : openaiOk ? "ready" : "missing key"}
          {model ? ` · ${model}` : ""}
        </span>
        <span aria-hidden>·</span>
        <span>
          {total} project{total === 1 ? "" : "s"}
        </span>
        <button
          type="button"
          onClick={() => setShowForm((v) => !v)}
          className="ml-auto border border-amber/70 px-3 py-1.5 text-amber transition hover:bg-amber/10"
        >
          {showForm ? "Close" : "New from topic"}
        </button>
        <button
          type="button"
          onClick={() => void load()}
          className="text-mute transition hover:text-amber"
        >
          Refresh
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={(e) => void onCreateFromTopic(e)}
          className="space-y-4 border border-line bg-ink/40 px-4 py-5 sm:px-6"
        >
          <p className="font-mono text-[10px] tracking-[0.1em] text-mute">NEW FROM TOPIC</p>
          <label className="block space-y-1.5">
            <span className="text-xs text-paper/80">Title</span>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Why credit card debt feels endless"
              className="w-full border border-line bg-ink px-3 py-2 text-sm text-paper outline-none focus:border-amber/60"
              disabled={creating}
              required
              minLength={8}
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-xs text-paper/80">Angle (optional)</span>
            <textarea
              value={angle}
              onChange={(e) => setAngle(e.target.value)}
              placeholder="Steer research (audience, must-cover, must-avoid)…"
              rows={3}
              className="w-full border border-line bg-ink px-3 py-2 text-sm text-paper outline-none focus:border-amber/60"
              disabled={creating}
            />
          </label>
          <button
            type="submit"
            disabled={creating}
            className="border border-amber/70 px-4 py-2 font-mono text-xs tracking-[0.1em] text-amber transition hover:bg-amber/10 disabled:opacity-50"
          >
            {creating ? "Creating…" : "Create project"}
          </button>
        </form>
      )}

      {error && (
        <p className="border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-sm text-rose-100">
          {error}
        </p>
      )}

      {loading && <p className="text-sm text-mute">Loading…</p>}

      {!loading && items.length === 0 && (
        <section className="border border-line/90 bg-ink/40 px-4 py-10 text-center sm:px-6">
          <p className="text-sm text-paper/85">
            No production projects yet. Open an opportunity and choose{" "}
            <span className="text-amber">Create Video Project</span>, or use{" "}
            <span className="text-amber">New from topic</span> above.
          </p>
          <a
            href="/intelligence/opportunities"
            className="mt-5 inline-block font-mono text-xs tracking-[0.1em] text-amber transition hover:text-amber/80"
          >
            Go to Opportunities →
          </a>
        </section>
      )}

      {!loading && items.length > 0 && (
        <div className="overflow-x-auto border border-line">
          <table className="w-full min-w-[640px] text-left text-sm">
            <thead>
              <tr className="border-b border-line font-mono text-[10px] tracking-[0.1em] text-mute">
                <th className="px-3 py-2 font-normal">Title</th>
                <th className="px-3 py-2 font-normal">Entry</th>
                <th className="px-3 py-2 font-normal">Status</th>
                <th className="px-3 py-2 font-normal">Research</th>
                <th className="px-3 py-2 font-normal">Updated</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr key={row.id} className="border-b border-line/70 hover:bg-ink/50">
                  <td className="px-3 py-2.5">
                    <a
                      href={`/production/${row.id}`}
                      className="text-paper transition hover:text-amber"
                    >
                      {row.title_snapshot}
                    </a>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-mute">
                    {isManualEntry(row) ? (
                      <span className="text-amber">manual</span>
                    ) : (
                      "opportunity"
                    )}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-mute">
                    {statusLabel(row.status)}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-mute">
                    {row.research_status}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-mute">
                    {new Date(row.updated_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
