"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { api, type Job, type VideoDetail } from "@/lib/api";
import { fmtDate, fmtDuration, fmtInt, fmtTimestamp } from "@/lib/format";

const JOB_DONE = new Set(["completed", "failed", "unavailable", "partially_completed"]);

export default function VideoPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [video, setVideo] = useState<VideoDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setVideo(await api.video(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    if (!job || JOB_DONE.has(job.status)) return;
    const t = setInterval(async () => {
      const next = await api.job(job.id);
      setJob(next);
      if (JOB_DONE.has(next.status)) {
        setBusy(false);
        load();
      }
    }, 1500);
    return () => clearInterval(t);
  }, [job]);

  if (!video) {
    return <p className="text-mute">{error ?? "Loading…"}</p>;
  }

  const t = video.transcript;
  const running = Boolean(job && !JOB_DONE.has(job.status));

  return (
    <div className="space-y-8">
      <div className="flex gap-4">
        <a href={`/intelligence/channels/${video.channel_id}`} className="font-mono text-xs text-mute hover:text-amber">
          ← Channel
        </a>
        <a href={`/intelligence/transcripts?channel=${video.channel_id}`} className="font-mono text-xs text-mute hover:text-amber">
          Transcripts
        </a>
      </div>

      <section className="flex flex-col gap-6 md:flex-row">
        {video.thumbnail_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={video.thumbnail_url} alt="" referrerPolicy="no-referrer" className="h-28 w-48 object-cover" />
        )}
        <div className="flex-1">
          <h1 className="text-2xl font-medium">{video.title}</h1>
          <p className="mt-1 font-mono text-xs text-mute">
            {video.youtube_video_id} · {video.content_format} · {fmtDuration(video.duration_seconds)} ·{" "}
            {fmtDate(video.published_at)}
          </p>
          <p className="mt-2 font-mono text-xs text-mute">
            Views {fmtInt(video.view_count)} · Likes {fmtInt(video.like_count)}
          </p>
          <div className="mt-3 flex gap-2">
            <a
              className="border border-line px-3 py-1.5 text-sm hover:border-amber"
              href={`https://www.youtube.com/watch?v=${video.youtube_video_id}`}
              target="_blank"
              rel="noreferrer"
            >
              Open on YouTube
            </a>
            <button
              className="border border-line px-3 py-1.5 text-sm hover:border-amber disabled:opacity-40"
              disabled={busy || running}
              onClick={async () => {
                setBusy(true);
                setJob(null);
                try {
                  const r = await api.fetchVideoTranscript(video.id);
                  if (!r.job_ids.length) {
                    setBusy(false);
                    await load();
                    return;
                  }
                  const next = await api.job(r.job_ids[0]);
                  setJob(next);
                  if (JOB_DONE.has(next.status)) {
                    setBusy(false);
                    await load();
                  }
                } catch (e) {
                  setBusy(false);
                  setError(e instanceof Error ? e.message : "Failed to enqueue");
                }
              }}
            >
              {running ? "Fetching transcript…" : "Fetch / refresh transcript"}
            </button>
          </div>
          {job && (
            <p className="mt-2 font-mono text-xs text-mute">
              Job {job.status}
              {job.progress && typeof job.progress.quality_status === "string"
                ? ` · quality ${job.progress.quality_status}`
                : ""}
              {job.error ? ` · ${job.error}` : ""}
            </p>
          )}
        </div>
      </section>

      <section className="border border-line p-4">
        <h2 className="text-sm font-medium">
          Transcript <span className="badge-fact">source · Apify</span>
        </h2>
        {running && <WaitingPanel status={job?.status ?? "pending"} />}
        {!t && !running && <EmptyPanel />}
        {t && (
          <>
            <div className="mt-3 grid gap-3 sm:grid-cols-3 md:grid-cols-6">
              <Meta label="Status" value={(t.quality_status ?? t.status).toUpperCase()} />
              <Meta label="Words" value={fmtInt(t.word_count)} />
              <Meta label="Segments" value={fmtInt(t.segment_count)} />
              <Meta label="Coverage" value={t.coverage_ratio != null ? `${(t.coverage_ratio * 100).toFixed(1)}%` : "—"} />
              <Meta label="Language" value={t.language ?? "—"} />
              <Meta label="Score" value={t.quality_score != null ? `${t.quality_score.toFixed(0)}/100` : "—"} />
            </div>
            <p className="mt-2 font-mono text-[11px] text-mute">
              {t.transcript_type ?? "type unknown"}
              {t.is_auto_generated === true ? " · auto-generated" : t.is_auto_generated === false ? " · manual" : ""}
              {t.parser_version ? ` · ${t.parser_version}` : ""}
            </p>
            {(t.keywords?.length || t.categories?.length) && (
              <div className="mt-4 space-y-3">
                {t.categories && t.categories.length > 0 && (
                  <div>
                    <div className="font-mono text-[11px] uppercase tracking-wider text-mute">
                      Category <span className="badge-fact">source</span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {t.categories.map((c) => (
                        <span key={c} className="border border-line px-2 py-0.5 font-mono text-[11px] text-paper/80">
                          {c}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                {t.keywords && t.keywords.length > 0 && (
                  <div>
                    <div className="font-mono text-[11px] uppercase tracking-wider text-mute">
                      Keywords <span className="badge-fact">source · YouTube tags via Apify</span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {t.keywords.map((k) => (
                        <span key={k} className="border border-amber/30 px-2 py-0.5 font-mono text-[11px] text-amber/90">
                          {k}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
            <div className="mt-6 max-h-[70vh] space-y-3 overflow-y-auto pr-2">
              {t.segments.map((s) => (
                <div key={s.segment_index} className="flex gap-4 text-sm">
                  <a
                    className="w-14 shrink-0 font-mono text-xs text-amber hover:underline"
                    href={`https://www.youtube.com/watch?v=${video.youtube_video_id}&t=${Math.floor(s.start_seconds)}s`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {fmtTimestamp(s.start_seconds)}
                  </a>
                  <p className="text-paper/90">{s.text}</p>
                </div>
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  );
}

function WaitingPanel({ status }: { status: string }) {
  const rows = [
    { t: "00:00", w: "w-5/6" },
    { t: "00:04", w: "w-3/4" },
    { t: "00:09", w: "w-4/5" },
    { t: "00:13", w: "w-2/3" },
    { t: "00:18", w: "w-3/5" },
  ];
  return (
    <div className="relative mt-4 overflow-hidden border border-amber/30 bg-black/30 p-5">
      <div className="pointer-events-none absolute inset-x-0 h-24 animate-caption-scan bg-gradient-to-b from-transparent via-amber/15 to-transparent" />
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 animate-live-dot rounded-full bg-amber" />
          <span className="font-mono text-[11px] uppercase tracking-[0.25em] text-amber">Live capture</span>
        </div>
        <span className="font-mono text-[11px] uppercase tracking-wider text-mute">{status}</span>
      </div>
      <p className="mt-3 text-sm text-paper/90">Pulling captions. This page updates the moment the job lands.</p>
      <div className="mt-4 flex h-8 items-end gap-1">
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((i) => (
          <span
            key={i}
            className="w-1.5 origin-bottom animate-eq-bar bg-amber/80"
            style={{ height: "100%", animationDelay: `${i * 0.08}s` }}
          />
        ))}
      </div>
      <div className="mt-5 space-y-2.5">
        {rows.map((row) => (
          <div key={row.t} className="flex items-center gap-4">
            <span className="w-12 shrink-0 font-mono text-[11px] text-amber/50">{row.t}</span>
            <div className={`h-2 ${row.w} rounded-sm bg-paper/10`} />
          </div>
        ))}
      </div>
    </div>
  );
}

function EmptyPanel() {
  return (
    <div className="mt-4 border border-dashed border-line bg-black/20 px-5 py-10 text-center">
      <div className="mx-auto flex h-10 items-end justify-center gap-1 opacity-50">
        {[4, 7, 5, 9, 6, 8, 3, 6, 10, 5, 7, 4].map((h, i) => (
          <span key={i} className="w-1 bg-mute" style={{ height: `${h * 3}px` }} />
        ))}
      </div>
      <p className="mt-5 font-mono text-[11px] uppercase tracking-[0.28em] text-mute">No captions in vault</p>
      <p className="mx-auto mt-2 max-w-md text-sm text-paper/70">
        This video has no stored transcript yet. Fetch it once. After that, timestamps live here for inspection — and later, for framework analysis.
      </p>
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="border border-line p-2">
      <div className="text-[11px] text-mute">{label}</div>
      <div className="font-mono text-sm">{value}</div>
    </div>
  );
}
