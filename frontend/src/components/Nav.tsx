"use client";

import { usePathname } from "next/navigation";
import { authDisabled, createClient } from "@/lib/supabase/client";
import { clearAccessTokenCache } from "@/lib/api";
import { ThemeToggle } from "@/components/ThemeToggle";

const INTELLIGENCE_LINKS = [
  { href: "/intelligence/competitors", label: "Competitors" },
  { href: "/intelligence/transcripts", label: "Transcripts" },
  { href: "/intelligence/audience", label: "Audience" },
  { href: "/intelligence/frameworks", label: "Frameworks" },
  { href: "/intelligence/thumbnails", label: "Thumbnails" },
  { href: "/intelligence/market", label: "Market" },
  { href: "/intelligence/discovery", label: "Discovery" },
  { href: "/intelligence/opportunities", label: "Opportunities" },
];

type AppMode = "hub" | "intelligence" | "production";

function modeFromPath(path: string): AppMode {
  if (path === "/") return "hub";
  if (path === "/production" || path.startsWith("/production/")) return "production";
  if (path === "/intelligence" || path.startsWith("/intelligence/")) return "intelligence";
  return "hub";
}

export function Nav() {
  const path = usePathname();
  const mode = modeFromPath(path);

  function active(href: string) {
    return path === href || path.startsWith(`${href}/`);
  }

  async function logout() {
    if (authDisabled()) return;
    try {
      clearAccessTokenCache();
      // Clear server cookies first so middleware does not bounce /login → /
      await fetch("/auth/signout", { method: "POST", credentials: "same-origin" });
      const supabase = createClient();
      await supabase.auth.signOut({ scope: "global" });
    } catch {
      /* still hard-navigate */
    }
    // Full reload — soft router.push races with leftover session cookies
    window.location.assign("/login");
  }

  return (
    <div className="flex min-w-0 items-center justify-between gap-3">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        {mode !== "hub" && (
          <a
            href="/"
            className="shrink-0 font-mono text-[10px] tracking-[0.12em] text-mute transition hover:text-amber"
          >
            Systems
          </a>
        )}

        {mode === "intelligence" && (
          <>
            <span className="hidden h-3 w-px shrink-0 bg-line sm:block" aria-hidden />
            <span className="hidden shrink-0 font-mono text-[10px] tracking-[0.14em] text-amber/80 sm:inline">
              Intelligence
            </span>
            <nav className="flex min-w-0 items-center gap-0.5 overflow-x-auto">
              {INTELLIGENCE_LINKS.map((link) => {
                const isActive = active(link.href);
                return (
                  <a
                    key={link.href}
                    href={link.href}
                    className={`relative shrink-0 px-2.5 py-1.5 font-mono text-[11px] tracking-[0.1em] transition sm:px-3 ${
                      isActive ? "text-amber" : "text-mute hover:text-paper"
                    }`}
                  >
                    {link.label}
                    {isActive && (
                      <span className="absolute inset-x-2.5 -bottom-[0.95rem] h-px bg-amber sm:inset-x-3" />
                    )}
                  </a>
                );
              })}
            </nav>
          </>
        )}

        {mode === "production" && (
          <>
            <span className="hidden h-3 w-px shrink-0 bg-line sm:block" aria-hidden />
            <nav className="flex min-w-0 items-center gap-0.5 overflow-x-auto">
              <a
                href="/production"
                className="relative shrink-0 px-2.5 py-1.5 font-mono text-[11px] tracking-[0.1em] text-amber sm:px-3"
              >
                Production
                <span className="absolute inset-x-2.5 -bottom-[0.95rem] h-px bg-amber sm:inset-x-3" />
              </a>
            </nav>
          </>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <ThemeToggle />
        {!authDisabled() && (
          <button
            type="button"
            onClick={logout}
            className="font-mono text-[11px] tracking-[0.1em] text-mute transition hover:text-paper"
          >
            Log out
          </button>
        )}
      </div>
    </div>
  );
}
