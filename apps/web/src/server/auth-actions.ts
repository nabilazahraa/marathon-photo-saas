"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAuthAdapter } from "../lib/auth/adapter.ts";
import { beginSignIn } from "../lib/auth/flow.ts";
import { readConfig } from "../lib/config.ts";
import { withFlash } from "../lib/notices.ts";
import { PENDING_COOKIE, SESSION_COOKIE, cookieOptions, currentSession, stores } from "./session.ts";

export async function signIn(): Promise<never> {
  const jar = await cookies();
  await stores.pending.take(jar.get(PENDING_COOKIE)?.value);
  const origin = readConfig().webOrigin;
  const result = origin
    ? await beginSignIn(getAuthAdapter(), stores.pending, `${origin}/auth/callback`)
    : ({ ok: false, reason: "signin_unavailable" } as const);
  if (!result.ok) redirect(withFlash("/login", { notice: result.reason }));
  jar.set(PENDING_COOKIE, result.pendingId, cookieOptions(result.maxAgeSeconds));
  redirect(result.redirectUrl);
}

/**
 * The public "Staff workspace" button: straight to the dashboard when already signed in,
 * otherwise straight to the identity provider. Failures land on /login with a notice.
 */
export async function openWorkspace(): Promise<never> {
  if (await currentSession()) redirect("/dashboard");
  return signIn();
}

export async function signOut(): Promise<never> {
  const jar = await cookies();
  await stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value);
  await stores.pending.take(jar.get(PENDING_COOKIE)?.value);
  jar.set(SESSION_COOKIE, "", cookieOptions(0));
  jar.set(PENDING_COOKIE, "", cookieOptions(0));
  redirect(getAuthAdapter()?.signOutUrl?.() ?? withFlash("/login", { notice: "signed_out" }));
}
