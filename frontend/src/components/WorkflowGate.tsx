type WorkflowGateProps = {
  title: string;
  body: string;
  href: string;
  cta: string;
};

/** Prerequisite callout when a tab cannot do useful work yet. */
export function WorkflowGate({ title, body, href, cta }: WorkflowGateProps) {
  return (
    <div className="border border-amber/45 bg-amber/[0.07] px-4 py-3" role="status">
      <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-amber">{title}</p>
      <p className="mt-1 max-w-2xl text-sm leading-relaxed text-paper/85">{body}</p>
      <a
        href={href}
        className="mt-2 inline-block font-mono text-xs tracking-[0.08em] text-amber transition hover:text-amber/80"
      >
        {cta} →
      </a>
    </div>
  );
}

/** One-line dependency strip under page titles. */
export function WorkflowNeeds({ steps }: { steps: string[] }) {
  return (
    <p className="font-mono text-[10px] tracking-[0.1em] text-mute">
      Needs {steps.join(" → ")}
    </p>
  );
}
