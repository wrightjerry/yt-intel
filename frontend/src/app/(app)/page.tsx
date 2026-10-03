"use client";

export default function HubPage() {
  return (
    <div className="page-enter mx-auto flex min-h-[70vh] max-w-3xl flex-col justify-center space-y-10 py-6">
      <section className="text-center sm:text-left">
        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-mute">Workspace</p>
        <h1 className="mt-2 text-3xl font-medium tracking-tight text-paper sm:text-4xl">
          Choose a system
        </h1>
        <p className="mt-2 max-w-xl text-sm leading-relaxed text-mute">
          Intelligence is the Phase 1–7 research desk. Production is where a chosen idea becomes a
          package — still early, but kept separate on purpose.
        </p>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <a
          href="/intelligence/competitors"
          className="group border border-line/90 bg-gradient-to-br from-white/[0.03] to-transparent p-5 transition hover:border-amber/70 hover:bg-amber/[0.04] sm:p-6"
        >
          <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-amber">Intelligence</p>
          <p className="mt-3 text-lg font-medium text-paper">Research desk</p>
          <p className="mt-2 text-sm leading-relaxed text-mute">
            Competitors, transcripts, audience, frameworks, thumbnails, market, discovery, and
            opportunities.
          </p>
          <span className="mt-5 inline-block font-mono text-xs tracking-[0.1em] text-amber transition group-hover:translate-x-0.5">
            Enter →
          </span>
        </a>

        <a
          href="/production"
          className="group border border-line/90 bg-gradient-to-br from-white/[0.03] to-transparent p-5 transition hover:border-amber/70 hover:bg-amber/[0.04] sm:p-6"
        >
          <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-amber">Production</p>
          <p className="mt-3 text-lg font-medium text-paper">Make the video</p>
          <p className="mt-2 text-sm leading-relaxed text-mute">
            Research → script → voice for a chosen opportunity. Packaging includes titles, thumbs,
            and tags. Stops at 8C Voice.
          </p>
          <span className="mt-5 inline-block font-mono text-xs tracking-[0.1em] text-amber transition group-hover:translate-x-0.5">
            Enter →
          </span>
        </a>
      </section>
    </div>
  );
}
