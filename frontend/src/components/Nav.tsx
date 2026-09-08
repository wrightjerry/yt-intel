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
    <nav className="flex min-w-0 max-w-full items-center gap-3 overflow-x-auto sm:gap-5">
      {LINKS.map((link) => (
        <a
          key={link.href}
          href={link.href}
          className={`shrink-0 font-mono text-xs tracking-wide ${
            active(link.href) ? "text-amber" : "text-mute hover:text-paper"
          }`}
        >
          {link.label}
        </a>
      ))}
      {!authDisabled() && path !== "/login" && (
        <button
          type="button"
          onClick={logout}
          className="shrink-0 font-mono text-xs tracking-wide text-mute hover:text-paper"
        >
          Log out
        </button>
      )}
    </nav>
  );
}
