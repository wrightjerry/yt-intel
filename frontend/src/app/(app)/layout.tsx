import { Nav } from "@/components/Nav";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="app-shell relative min-h-screen">
      <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
        <div className="app-shell-glow absolute -left-24 top-0 h-[28rem] w-[28rem] rounded-full" />
        <div className="app-shell-glow-soft absolute right-0 top-32 h-[22rem] w-[22rem] rounded-full" />
      </div>

      <header className="app-header sticky top-0 z-40 border-b border-line/80">
        <div className="mx-auto flex max-w-7xl min-w-0 items-center gap-4 px-5 py-3.5 sm:gap-6 sm:px-6">
          <a href="/" className="group flex shrink-0 items-center gap-2.5">
            <span className="h-1.5 w-1.5 rounded-full bg-amber shadow-[0_0_10px_rgb(var(--amber)/0.7)] transition group-hover:scale-125" />
            <span className="font-mono text-sm tracking-[0.22em] text-amber">YT-INTEL</span>
          </a>
          <div className="min-w-0 flex-1">
            <Nav />
          </div>
        </div>
      </header>

      <main className="app-main relative z-10 mx-auto min-w-0 max-w-7xl px-5 py-8 sm:px-6 sm:py-10">
        {children}
      </main>
    </div>
  );
}
