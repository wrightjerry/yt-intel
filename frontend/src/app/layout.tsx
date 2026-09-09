import type { Metadata } from "next";
import "./globals.css";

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
      <body className="min-h-screen bg-ink text-paper antialiased">{children}</body>
    </html>
  );
}
