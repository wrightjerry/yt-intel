"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type ProductionProject } from "@/lib/api";
import { PageHero } from "@/components/PageHero";

function statusLabel(status: string): string {
  if (status === "research_ready") return "Research ready";
  if (status === "approved_for_script") return "Approved for script";
  if (status === "researching") return "Researching";
  return status;
}

export default function ProductionListPage() {
  const [items, setItems] = useState<ProductionProject[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openaiOk, setOpenaiOk] = useState<boolean | null>(null);
  const [model, setModel] = useState<string>("");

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

  return (
    <div className="page-enter space-y-8">
      <PageHero
        title="Production"
        description={
          <>
            Phase 8A — research and creative foundation for one opportunity. Create a project from
            Opportunities, run research, then approve for script (8B later).
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] tracking-[0.08em] text-mute">
        <span>Stage 8A</span>
        <span aria-hidden>·</span>
        <span>
          OpenAI {openaiOk === null ? "…" : openaiOk ? "ready" : "missing key"}
          {model ? ` · ${model}` : ""}
        </span>
        <span aria-hidden>·</span>
        <span>{total} project{total === 1 ? "" : "s"}</span>
        <button
          type="button"
          onClick={() => void load()}
          className="ml-auto text-mute transition hover:text-amber"
        >
          Refresh
        </button>
      </div>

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
            <span className="text-amber">Create Video Project</span>.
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
