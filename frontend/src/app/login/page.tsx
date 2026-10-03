"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { authDisabled, createClient } from "@/lib/supabase/client";
import { ThemeToggle } from "@/components/ThemeToggle";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  if (authDisabled()) {
    return (
      <div className="login-shell relative flex min-h-screen flex-col items-center justify-center px-6">
        <div className="absolute right-5 top-5 z-10 sm:right-6 sm:top-6">
          <ThemeToggle />
        </div>
        <div className="login-enter w-full max-w-sm space-y-6 text-center">
          <p className="font-mono text-3xl tracking-[0.28em] text-amber sm:text-4xl">YT-INTEL</p>
          <p className="text-sm text-mute">
            Auth is disabled locally (
            <code className="text-paper">NEXT_PUBLIC_AUTH_DISABLED=true</code>).
          </p>
          <a
            href="/"
            className="inline-block border border-amber px-5 py-2.5 font-mono text-xs tracking-[0.14em] text-amber transition hover:bg-amber/10"
          >
            Continue →
          </a>
        </div>
      </div>
    );
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const supabase = createClient();
      const { error: err } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (err) throw err;
      router.replace("/");
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-shell relative flex min-h-screen flex-col">
      <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
        <div className="login-grid absolute inset-0 opacity-[0.35]" />
        <div className="login-glow absolute left-1/2 top-[28%] h-[42rem] w-[42rem] -translate-x-1/2 -translate-y-1/2 rounded-full" />
      </div>

      <div className="absolute right-5 top-5 z-20 sm:right-6 sm:top-6">
        <ThemeToggle />
      </div>

      <main className="relative z-10 flex flex-1 flex-col items-center justify-center px-6 py-16">
        <div className="login-enter w-full max-w-sm">
          <div className="mb-10 text-center">
            <p className="font-mono text-3xl tracking-[0.28em] text-amber sm:text-4xl">YT-INTEL</p>
            <p className="mt-4 text-sm leading-relaxed text-mute">
              Invite-only closed beta. Sign in with the email and password your admin created for you.
            </p>
          </div>

          <form onSubmit={onSubmit} className="space-y-5">
            <label className="block space-y-2">
              <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-mute">Email</span>
              <input
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full border border-line bg-ink/80 px-3 py-2.5 text-sm text-paper outline-none transition placeholder:text-mute/50 focus:border-amber"
                placeholder="you@example.com"
              />
            </label>
            <label className="block space-y-2">
              <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-mute">Password</span>
              <input
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full border border-line bg-ink/80 px-3 py-2.5 text-sm text-paper outline-none transition focus:border-amber"
              />
            </label>
            {error && (
              <p className="text-sm text-rust" role="alert">
                {error}
              </p>
            )}
            <button
              type="submit"
              disabled={loading}
              className="w-full border border-amber bg-amber/10 px-4 py-2.5 font-mono text-xs tracking-[0.16em] text-amber transition hover:bg-amber/20 disabled:opacity-50"
            >
              {loading ? "Signing in…" : "Sign in"}
            </button>
          </form>
        </div>
      </main>

      <footer className="relative z-10 px-6 pb-8 text-center">
        <p className="font-mono text-[10px] tracking-[0.12em] text-mute/70">
          Reverse-engineer what breakout videos do differently
        </p>
      </footer>
    </div>
  );
}
