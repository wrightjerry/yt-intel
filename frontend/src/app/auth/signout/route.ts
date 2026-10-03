import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

/** Server-side sign-out so auth cookies are cleared before the client navigates. */
export async function POST() {
  if (process.env.NEXT_PUBLIC_AUTH_DISABLED === "true") {
    return NextResponse.json({ ok: true, auth_disabled: true });
  }

  const supabase = await createClient();
  const { error } = await supabase.auth.signOut();
  if (error) {
    return NextResponse.json({ ok: false, error: error.message }, { status: 500 });
  }
  return NextResponse.json({ ok: true });
}
