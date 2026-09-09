import { Nav } from "@/components/Nav";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-7xl min-w-0 items-center justify-between gap-4 px-6 py-4">
          <div className="flex min-w-0 items-center gap-4 sm:gap-8">
            <a href="/" className="flex shrink-0 items-baseline gap-3">
              <span className="font-mono text-sm tracking-[0.2em] text-amber">YT-INTEL</span>
            </a>
            <Nav />
          </div>
          <p className="hidden min-w-0 shrink truncate text-xs text-mute lg:block">
            APIs determine facts · Statistics determine anomalies
          </p>
        </div>
      </header>
      <main className="mx-auto min-w-0 max-w-7xl px-6 py-8">{children}</main>
    </>
  );
}
