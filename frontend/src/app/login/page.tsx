"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { authDisabled, createClient } from "@/lib/supabase/client";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  if (authDisabled()) {
    return (
      <div className="mx-auto max-w-md space-y-4">
        <h1 className="font-mono text-sm tracking-[0.2em] text-amber">LOGIN</h1>
        <p className="text-sm text-mute">
          Auth is disabled locally (<code className="text-paper">NEXT_PUBLIC_AUTH_DISABLED=true</code>).
          Open the app at the home page.
        </p>
        <a href="/" className="inline-block font-mono text-xs text-amber hover:underline">
          Continue →
        </a>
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
    <div className="mx-auto max-w-md space-y-6">
      <div>
        <h1 className="font-mono text-sm tracking-[0.2em] text-amber">LOGIN</h1>
        <p className="mt-2 text-sm text-mute">
          Invite-only closed beta. Sign in with the email and password your admin created for you.
        </p>
      </div>
      <form onSubmit={onSubmit} className="space-y-4">
        <label className="block space-y-2">
          <span className="font-mono text-xs text-mute">Email</span>
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full border border-line bg-ink px-3 py-2 text-sm text-paper outline-none focus:border-amber"
          />
        </label>
        <label className="block space-y-2">
          <span className="font-mono text-xs text-mute">Password</span>
          <input
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full border border-line bg-ink px-3 py-2 text-sm text-paper outline-none focus:border-amber"
          />
        </label>
        {error && <p className="text-sm text-red-400">{error}</p>}
        <button
          type="submit"
          disabled={loading}
          className="border border-amber px-4 py-2 font-mono text-xs tracking-wide text-amber hover:bg-amber/10 disabled:opacity-50"
        >
          {loading ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
