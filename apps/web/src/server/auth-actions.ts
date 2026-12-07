"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAuthAdapter } from "../lib/auth/adapter.ts";
import { beginSignIn } from "../lib/auth/flow.ts";
import { readConfig } from "../lib/config.ts";
import { withFlash } from "../lib/notices.ts";
import { PENDING_COOKIE, SESSION_COOKIE, cookieOptions, stores } from "./session.ts";

export async function signIn(): Promise<never> {
  const jar = await cookies();
  let storeFailed = false;
  try { await stores.pending.take(jar.get(PENDING_COOKIE)?.value); }
  catch { storeFailed = true; }
  // Redirects stay outside the try block so Next.js control flow is never swallowed.
  if (storeFailed) redirect(withFlash("/login", { notice: "signin_unavailable" }));
  const origin = readConfig().webOrigin;
  const result = origin
    ? await beginSignIn(getAuthAdapter(), stores.pending, `${origin}/auth/callback`)
    : ({ ok: false, reason: "signin_unavailable" } as const);
  if (!result.ok) redirect(withFlash("/login", { notice: result.reason }));
  jar.set(PENDING_COOKIE, result.pendingId, cookieOptions(result.maxAgeSeconds));
  redirect(result.redirectUrl);
}

export async function signOut(): Promise<never> {
  const jar = await cookies();
  await stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value);
  await stores.pending.take(jar.get(PENDING_COOKIE)?.value);
  jar.set(SESSION_COOKIE, "", cookieOptions(0));
  jar.set(PENDING_COOKIE, "", cookieOptions(0));
  redirect(getAuthAdapter()?.signOutUrl?.() ?? withFlash("/login", { notice: "signed_out" }));
}
