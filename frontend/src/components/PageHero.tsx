import type { ReactNode } from "react";
import { ChannelAvatar } from "@/components/ChannelAvatar";
import { WorkflowNeeds } from "@/components/WorkflowGate";

type PageHeroProps = {
  title: string;
  description: ReactNode;
  needs?: string[];
};

/** Shared page masthead — matches Competitors visual language. */
export function PageHero({ title, description, needs }: PageHeroProps) {
  return (
    <section className="relative overflow-hidden border border-line/90 bg-gradient-to-br from-white/[0.03] to-transparent px-4 py-4 sm:px-5 sm:py-5">
      <div
        className="pointer-events-none absolute -right-12 -top-16 h-40 w-40 rounded-full bg-amber/[0.06] blur-3xl"
        aria-hidden
      />
      <h1 className="text-2xl font-medium tracking-tight text-paper sm:text-3xl">{title}</h1>
      <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-mute">{description}</p>
      {needs && needs.length > 0 ? (
        <div className="mt-2.5">
          <WorkflowNeeds steps={needs} />
        </div>
      ) : null}
    </section>
  );
}

export function ChannelSelect({
  value,
  onChange,
  options,
  label = "Channel",
}: {
  value: string;
  onChange: (id: string) => void;
  options: { id: string; label: string }[];
  label?: string;
}) {
  return (
    <label className="block max-w-md space-y-2">
      <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-mute">{label}</span>
      <select
        className="w-full border border-line bg-ink/80 px-3 py-2.5 text-sm text-paper outline-none transition focus:border-amber"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        <option value="">Select a channel</option>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function ChannelChipRow({
  channels,
  activeId,
  onSelect,
}: {
  channels: { id: string; title: string; thumbnail_url: string | null }[];
  activeId: string;
  onSelect: (id: string) => void;
}) {
  if (channels.length === 0) return null;
  return (
    <section className="flex flex-wrap gap-2">
      {channels.map((c) => {
        const on = c.id === activeId;
        return (
          <button
            key={c.id}
            type="button"
            onClick={() => onSelect(c.id)}
            className={`flex items-center gap-2 border px-3 py-1.5 text-sm transition ${
              on
                ? "border-amber bg-amber/10 text-amber"
                : "border-line text-paper/90 hover:border-amber/60 hover:bg-amber/[0.04]"
            }`}
          >
            <ChannelAvatar src={c.thumbnail_url} title={c.title} size={20} />
            {c.title}
          </button>
        );
      })}
    </section>
  );
}

export function SubTabNav<T extends string>({
  tabs,
  active,
  onChange,
}: {
  tabs: { key: T; label: string }[];
  active: T;
  onChange: (key: T) => void;
}) {
  return (
    <nav className="flex flex-wrap gap-1 border-b border-line/90">
      {tabs.map((t) => {
        const on = t.key === active;
        return (
          <button
            key={t.key}
            type="button"
            onClick={() => onChange(t.key)}
            className={`relative px-3 py-2.5 font-mono text-[11px] tracking-[0.1em] transition ${
              on ? "text-amber" : "text-mute hover:text-paper"
            }`}
          >
            {t.label}
            {on && <span className="absolute inset-x-3 -bottom-px h-px bg-amber" />}
          </button>
        );
      })}
    </nav>
  );
}
