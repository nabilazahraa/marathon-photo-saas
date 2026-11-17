import type { StaffAuthAdapter } from "./adapter.ts";
import { ExpiringStore, PENDING_MAX_AGE_MS, type SessionStore, type StaffTokens } from "./session-store.ts";

export interface PendingSignIn {
  transaction: string;
}

export type BeginResult =
  | { ok: true; redirectUrl: string; pendingId: string; maxAgeSeconds: number }
  | { ok: false; reason: "signin_unavailable" | "signin_failed" };

export async function beginSignIn(
  adapter: StaffAuthAdapter | null,
  pending: ExpiringStore<PendingSignIn>,
  callbackUrl: string,
  now: number = Date.now(),
): Promise<BeginResult> {
  if (!adapter) return { ok: false, reason: "signin_unavailable" };
  let start;
  try {
    start = await adapter.startSignIn(callbackUrl);
  } catch {
    return { ok: false, reason: "signin_failed" };
  }
  if (!isSafeRedirect(start.redirectUrl)) return { ok: false, reason: "signin_failed" };
  const pendingId = pending.put({ transaction: start.transaction }, now + PENDING_MAX_AGE_MS);
  return {
    ok: true,
    redirectUrl: start.redirectUrl,
    pendingId,
    maxAgeSeconds: PENDING_MAX_AGE_MS / 1000,
  };
}

export type FinishResult =
  | { ok: true; sessionId: string; maxAgeSeconds: number }
  | { ok: false; reason: "signin_unavailable" | "signin_failed" };

export async function finishSignIn(
  adapter: StaffAuthAdapter | null,
  pending: ExpiringStore<PendingSignIn>,
  sessions: SessionStore,
  pendingId: string | undefined,
  callback: URLSearchParams,
  callbackUrl: string,
  authorize: (tokens: StaffTokens) => Promise<boolean>,
): Promise<FinishResult> {
  // The pending attempt is single use, even when the callback fails.
  const attempt = pending.take(pendingId);
  if (!adapter) return { ok: false, reason: "signin_unavailable" };
  if (!attempt) return { ok: false, reason: "signin_failed" };
  let tokens;
  try {
    tokens = await adapter.completeSignIn(callback, attempt.transaction, callbackUrl);
    if (!tokens || !(await authorize(tokens))) return { ok: false, reason: "signin_failed" };
  } catch {
    return { ok: false, reason: "signin_failed" };
  }
  if (!tokens) return { ok: false, reason: "signin_failed" };
  const session = sessions.create(tokens);
  if (!session) return { ok: false, reason: "signin_failed" };
  return { ok: true, sessionId: session.id, maxAgeSeconds: session.maxAgeSeconds };
}

/** Provider redirects must be absolute https URLs (http only for loopback hosts). */
export function isSafeRedirect(value: string): boolean {
  try {
    const url = new URL(value);
    if (url.username || url.password) return false;
    if (url.protocol === "https:") return true;
    return url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  } catch {
    return false;
  }
}
