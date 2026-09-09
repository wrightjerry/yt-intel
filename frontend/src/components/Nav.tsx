"use client";

import { usePathname, useRouter } from "next/navigation";
import { authDisabled, createClient } from "@/lib/supabase/client";

const LINKS = [
  { href: "/", label: "Competitors" },
  { href: "/transcripts", label: "Transcripts" },
  { href: "/audience", label: "Audience" },
  { href: "/frameworks", label: "Frameworks" },
  { href: "/thumbnails", label: "Thumbnails" },
];

export function Nav() {
  const path = usePathname();
  const router = useRouter();

  function active(href: string) {
    if (href === "/") return path === "/";
    return path === href || path.startsWith(`${href}/`);
  }

  async function logout() {
    if (authDisabled()) return;
    const supabase = createClient();
    await supabase.auth.signOut();
    router.push("/login");
    router.refresh();
  }

  return (
    <div className="flex min-w-0 items-center justify-between gap-3">
      <nav className="flex min-w-0 items-center gap-0.5 overflow-x-auto">
        {LINKS.map((link) => {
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

      {!authDisabled() && (
        <button
          type="button"
          onClick={logout}
          className="shrink-0 font-mono text-[11px] tracking-[0.1em] text-mute transition hover:text-paper"
        >
          Log out
        </button>
      )}
    </div>
  );
}
