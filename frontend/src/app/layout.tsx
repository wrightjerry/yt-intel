import type { Metadata } from "next";
import "./globals.css";
import { Nav } from "@/components/Nav";

export const metadata: Metadata = {
  title: "yt-intel — Competitive Intelligence",
  description: "Reverse-engineer YouTube channels from public facts and derived metrics.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="min-h-screen bg-ink text-paper antialiased">
        <header className="border-b border-line">
          <div className="mx-auto flex max-w-7xl min-w-0 items-center justify-between gap-4 px-6 py-4">
            <div className="flex min-w-0 items-center gap-4 sm:gap-8">
              <a href="/" className="shrink-0 flex items-baseline gap-3">
                <span className="font-mono text-sm tracking-[0.2em] text-amber">YT-INTEL</span>
              </a>
              <Nav />
            </div>
            <p className="hidden shrink min-w-0 truncate text-xs text-mute lg:block">
              APIs determine facts · Statistics determine anomalies
            </p>
          </div>
        </header>
        <main className="mx-auto max-w-7xl min-w-0 px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
