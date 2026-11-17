"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAuthAdapter } from "../lib/auth/adapter.ts";
import { beginSignIn } from "../lib/auth/flow.ts";
import { readConfig } from "../lib/config.ts";
import { withFlash } from "../lib/notices.ts";
import { PENDING_COOKIE, SESSION_COOKIE, cookieOptions, stores } from "./session.ts";

export async function signIn(): Promise<never> {
  const origin = readConfig().webOrigin;
  const result = origin
    ? await beginSignIn(getAuthAdapter(), stores.pending, `${origin}/auth/callback`)
    : ({ ok: false, reason: "signin_unavailable" } as const);
  if (!result.ok) redirect(withFlash("/login", { notice: result.reason }));
  (await cookies()).set(PENDING_COOKIE, result.pendingId, cookieOptions(result.maxAgeSeconds));
  redirect(result.redirectUrl);
}

export async function signOut(): Promise<never> {
  const jar = await cookies();
  stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value);
  jar.delete(SESSION_COOKIE);
  redirect(withFlash("/login", { notice: "signed_out" }));
}
