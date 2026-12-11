"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getAuthAdapter } from "../lib/auth/adapter.ts";
import { authorizeStaff } from "../lib/auth/authorize.ts";
import {
  beginSignIn, completeNewPassword, completePasswordReset, passwordSignIn, requestPasswordReset,
  type PasswordResult, type ResetResult,
} from "../lib/auth/flow.ts";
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

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

/** Shared ending for both password steps. Redirects stay outside any try block. */
async function finishPassword(result: PasswordResult): Promise<never> {
  const jar = await cookies();
  if (result.ok) {
    // Replace any earlier session so a fixed cookie cannot survive sign-in.
    let replaced = true;
    try { await stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value); }
    catch { replaced = false; }
    if (!replaced) {
      try { await stores.sessions.destroy(result.sessionId); } catch { /* It expires on its own. */ }
      redirect(withFlash("/login", { notice: "signin_failed" }));
    }
    jar.set(PENDING_COOKIE, "", cookieOptions(0));
    jar.set(SESSION_COOKIE, result.sessionId, cookieOptions(result.maxAgeSeconds));
    redirect("/dashboard");
  }
  if (result.reason === "new_password_required" || result.reason === "password_rejected") {
    jar.set(PENDING_COOKIE, result.pendingId, cookieOptions(result.maxAgeSeconds));
    redirect(result.reason === "password_rejected"
      ? withFlash("/login?step=new-password", { notice: "password_rejected" })
      : "/login?step=new-password");
  }
  jar.set(PENDING_COOKIE, "", cookieOptions(0));
  redirect(withFlash("/login", { notice: result.reason }));
}

/** Email and password typed on /login. The values are used once and never stored or logged. */
export async function signInWithPassword(form: FormData): Promise<never> {
  const jar = await cookies();
  const { apiBaseUrl } = readConfig();
  let result: PasswordResult;
  try {
    // An unfinished earlier attempt is dropped before a new one starts.
    await stores.pending.take(jar.get(PENDING_COOKIE)?.value);
    result = apiBaseUrl
      ? await passwordSignIn(getAuthAdapter(), stores.pending, stores.sessions,
          { email: field(form, "email"), password: field(form, "password") },
          (tokens) => authorizeStaff(tokens, apiBaseUrl))
      : { ok: false, reason: "signin_unavailable" };
  } catch {
    result = { ok: false, reason: "signin_unavailable" };
  }
  return finishPassword(result);
}

/** New password for a staff member signing in with a temporary one. */
export async function setNewPassword(form: FormData): Promise<never> {
  const jar = await cookies();
  const { apiBaseUrl } = readConfig();
  const pendingId = jar.get(PENDING_COOKIE)?.value;
  const password = field(form, "newPassword");
  if (password !== field(form, "confirmPassword")) {
    // Nothing is consumed: the held attempt is still there for a corrected retry.
    redirect(withFlash("/login?step=new-password", { notice: "passwords_differ" }));
  }
  let result: PasswordResult;
  try {
    result = apiBaseUrl
      ? await completeNewPassword(getAuthAdapter(), stores.pending, stores.sessions, pendingId, password,
          (tokens) => authorizeStaff(tokens, apiBaseUrl))
      : { ok: false, reason: "signin_unavailable" };
  } catch {
    result = { ok: false, reason: "signin_unavailable" };
  }
  return finishPassword(result);
}

/** Shared ending for both reset steps. Redirects stay outside any try block. */
async function finishReset(result: ResetResult): Promise<never> {
  const jar = await cookies();
  if (result.ok) {
    jar.set(PENDING_COOKIE, "", cookieOptions(0));
    redirect(withFlash("/login", { notice: "password_reset" }));
  }
  if (result.reason === "reset_started" || result.reason === "code_rejected" || result.reason === "password_rejected") {
    jar.set(PENDING_COOKIE, result.pendingId, cookieOptions(result.maxAgeSeconds));
    redirect(result.reason === "reset_started" ? "/login?step=reset-code"
      : withFlash("/login?step=reset-code", { notice: result.reason === "code_rejected" ? "reset_code_rejected" : "password_rejected" }));
  }
  jar.set(PENDING_COOKIE, "", cookieOptions(0));
  redirect(result.reason === "signin_unavailable"
    ? withFlash("/login", { notice: "signin_unavailable" })
    : withFlash("/login?step=reset", { notice: result.reason }));
}

/** "Forgot your password?": the provider emails a code if the account exists. */
export async function requestReset(form: FormData): Promise<never> {
  const jar = await cookies();
  let result: ResetResult;
  try {
    await stores.pending.take(jar.get(PENDING_COOKIE)?.value);
    result = await requestPasswordReset(getAuthAdapter(), stores.pending, field(form, "email"));
  } catch {
    result = { ok: false, reason: "reset_unavailable" };
  }
  return finishReset(result);
}

/** The emailed code and the new password. Success returns to the sign-in form. */
export async function completeReset(form: FormData): Promise<never> {
  const jar = await cookies();
  const password = field(form, "newPassword");
  if (password !== field(form, "confirmPassword")) {
    // Nothing is consumed: the held reset is still there for a corrected retry.
    redirect(withFlash("/login?step=reset-code", { notice: "passwords_differ" }));
  }
  let result: ResetResult;
  try {
    result = await completePasswordReset(getAuthAdapter(), stores.pending, jar.get(PENDING_COOKIE)?.value,
      field(form, "code"), password);
  } catch {
    result = { ok: false, reason: "reset_unavailable" };
  }
  return finishReset(result);
}

export async function signOut(): Promise<never> {
  const jar = await cookies();
  await stores.sessions.destroy(jar.get(SESSION_COOKIE)?.value);
  await stores.pending.take(jar.get(PENDING_COOKIE)?.value);
  jar.set(SESSION_COOKIE, "", cookieOptions(0));
  jar.set(PENDING_COOKIE, "", cookieOptions(0));
  redirect(getAuthAdapter()?.signOutUrl?.() ?? withFlash("/login", { notice: "signed_out" }));
}
