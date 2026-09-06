"use client";

import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Competitors" },
  { href: "/transcripts", label: "Transcripts" },
  { href: "/audience", label: "Audience" },
  { href: "/frameworks", label: "Frameworks" },
  { href: "/thumbnails", label: "Thumbnails" },
];

export function Nav() {
  const path = usePathname();

  function active(href: string) {
    if (href === "/") return path === "/";
    return path === href || path.startsWith(`${href}/`);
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
    </nav>
  );
}
