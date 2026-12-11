import type { StaffAuthAdapter } from "./adapter.ts";
import { PENDING_MAX_AGE_MS, type AsyncExpiringStore, type StaffSessionStore, type StaffTokens } from "./session-store.ts";

export interface PendingSignIn {
  transaction: string;
  /** Set for a new-password or reset step, so a retry keeps the original deadline. */
  deadline?: number;
}

export type BeginResult =
  | { ok: true; redirectUrl: string; pendingId: string; maxAgeSeconds: number }
  | { ok: false; reason: "signin_unavailable" | "signin_failed" };

export async function beginSignIn(
  adapter: StaffAuthAdapter | null,
  pending: AsyncExpiringStore<PendingSignIn>,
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
  let pendingId;
  try { pendingId = await pending.put({ transaction: start.transaction }, now + PENDING_MAX_AGE_MS); }
  catch { return { ok: false, reason: "signin_failed" }; }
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
  pending: AsyncExpiringStore<PendingSignIn>,
  sessions: StaffSessionStore,
  pendingId: string | undefined,
  callback: URLSearchParams,
  callbackUrl: string,
  authorize: (tokens: StaffTokens) => Promise<boolean>,
): Promise<FinishResult> {
  // The pending attempt is single use, even when the callback fails.
  let attempt;
  try { attempt = await pending.take(pendingId); }
  catch { return { ok: false, reason: "signin_failed" }; }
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
  let session;
  try { session = await sessions.create(tokens); }
  catch { return { ok: false, reason: "signin_failed" }; }
  if (!session) return { ok: false, reason: "signin_failed" };
  return { ok: true, sessionId: session.id, maxAgeSeconds: session.maxAgeSeconds };
}

export type PasswordResult =
  | { ok: true; sessionId: string; maxAgeSeconds: number }
  /** The provider wants a new password first; the attempt is held server-side. */
  | { ok: false; reason: "new_password_required" | "password_rejected"; pendingId: string; maxAgeSeconds: number }
  /**
   * Only from the new-password step, where "check your email and password" would mislead:
   * `new_password_ended` when the held attempt is gone or the provider no longer accepts it,
   * `new_password_saved` when the provider saved the password but no session was opened.
   */
  | { ok: false; reason: "new_password_ended" | "new_password_saved" }
  | { ok: false; reason: "signin_unavailable" | "signin_failed" };

const REFUSED = { ok: false, reason: "signin_failed" } as const;
const STEP_ENDED = { ok: false, reason: "new_password_ended" } as const;

/** Cognito accepts 6 to 256 characters; the floor here only rejects an empty field. */
function usablePassword(value: string): boolean {
  return value.length >= 1 && value.length <= 256;
}

/** The API decides rights before any session exists, exactly as for the callback flow. */
async function openSession(
  tokens: StaffTokens,
  sessions: StaffSessionStore,
  authorize: (tokens: StaffTokens) => Promise<boolean>,
): Promise<PasswordResult> {
  try {
    if (!(await authorize(tokens))) return REFUSED;
    const session = await sessions.create(tokens);
    return session ? { ok: true, sessionId: session.id, maxAgeSeconds: session.maxAgeSeconds } : REFUSED;
  } catch {
    return REFUSED;
  }
}

async function holdNewPassword(
  pending: AsyncExpiringStore<PendingSignIn>,
  transaction: string,
  deadline: number,
  now: number,
  reason: "new_password_required" | "password_rejected",
): Promise<PasswordResult> {
  const maxAgeSeconds = Math.floor((deadline - now) / 1000);
  if (maxAgeSeconds < 1) return REFUSED;
  try {
    return { ok: false, reason, pendingId: await pending.put({ transaction, deadline }, deadline), maxAgeSeconds };
  } catch {
    return REFUSED;
  }
}

/** Cognito usernames are at most 128 characters. */
function usableEmail(email: string): boolean {
  return email.length >= 3 && email.length <= 128 && email.includes("@") && !/[\s\x00-\x1f\x7f]/.test(email);
}

/** Email and password from the dashboard's own form. Wrong values and errors look alike. */
export async function passwordSignIn(
  adapter: StaffAuthAdapter | null,
  pending: AsyncExpiringStore<PendingSignIn>,
  sessions: StaffSessionStore,
  credentials: { email: string; password: string },
  authorize: (tokens: StaffTokens) => Promise<boolean>,
  now: number = Date.now(),
): Promise<PasswordResult> {
  if (!adapter) return { ok: false, reason: "signin_unavailable" };
  const email = credentials.email.trim();
  // The password is never trimmed.
  if (!usableEmail(email) || !usablePassword(credentials.password)) return REFUSED;
  let result;
  try { result = await adapter.passwordSignIn(email, credentials.password); }
  catch { return REFUSED; }
  if (result.kind === "tokens") return openSession(result.tokens, sessions, authorize);
  if (result.kind === "new_password_required") {
    return holdNewPassword(pending, result.transaction, now + PENDING_MAX_AGE_MS, now, "new_password_required");
  }
  return REFUSED;
}

/** Second step for a temporary password. The held attempt is consumed before the provider call. */
export async function completeNewPassword(
  adapter: StaffAuthAdapter | null,
  pending: AsyncExpiringStore<PendingSignIn>,
  sessions: StaffSessionStore,
  pendingId: string | undefined,
  newPassword: string,
  authorize: (tokens: StaffTokens) => Promise<boolean>,
  now: number = Date.now(),
): Promise<PasswordResult> {
  let attempt;
  try { attempt = await pending.take(pendingId); }
  catch { return STEP_ENDED; }
  if (!adapter) return { ok: false, reason: "signin_unavailable" };
  // Callback-flow attempts carry no deadline and can never be answered here.
  if (!attempt || attempt.deadline === undefined) return STEP_ENDED;
  if (!usablePassword(newPassword)) {
    return holdNewPassword(pending, attempt.transaction, attempt.deadline, now, "password_rejected");
  }
  let result;
  try { result = await adapter.completeNewPassword(attempt.transaction, newPassword); }
  catch { return STEP_ENDED; }
  if (result.kind === "tokens") {
    const opened = await openSession(result.tokens, sessions, authorize);
    return opened.ok ? opened : { ok: false, reason: "new_password_saved" };
  }
  if (result.kind === "password_rejected") {
    return holdNewPassword(pending, attempt.transaction, attempt.deadline, now, "password_rejected");
  }
  return STEP_ENDED;
}

/** Reset codes arrive by email, so this step is held longer than a sign-in attempt. */
export const RESET_MAX_AGE_MS = 30 * 60 * 1000;

export type ResetResult =
  | { ok: true }
  /** The reset is held server-side; the browser gets only the pending cookie. */
  | { ok: false; reason: "reset_started" | "code_rejected" | "password_rejected"; pendingId: string; maxAgeSeconds: number }
  | { ok: false; reason: "signin_unavailable" | "reset_unavailable" | "reset_failed" };

const RESET_ENDED = { ok: false, reason: "reset_failed" } as const;

async function holdReset(
  pending: AsyncExpiringStore<PendingSignIn>,
  transaction: string,
  deadline: number,
  now: number,
  reason: "reset_started" | "code_rejected" | "password_rejected",
): Promise<ResetResult> {
  const maxAgeSeconds = Math.floor((deadline - now) / 1000);
  if (maxAgeSeconds < 1) return RESET_ENDED;
  try {
    return { ok: false, reason, pendingId: await pending.put({ transaction, deadline }, deadline), maxAgeSeconds };
  } catch {
    return { ok: false, reason: "reset_unavailable" };
  }
}

/** Starts a reset. The result is the same whether or not the email has an account. */
export async function requestPasswordReset(
  adapter: StaffAuthAdapter | null,
  pending: AsyncExpiringStore<PendingSignIn>,
  rawEmail: string,
  now: number = Date.now(),
): Promise<ResetResult> {
  if (!adapter) return { ok: false, reason: "signin_unavailable" };
  const email = rawEmail.trim();
  if (!usableEmail(email)) return RESET_ENDED;
  let transaction;
  try { transaction = await adapter.requestPasswordReset(email); }
  catch { transaction = null; }
  if (!transaction) return { ok: false, reason: "reset_unavailable" };
  return holdReset(pending, transaction, now + RESET_MAX_AGE_MS, now, "reset_started");
}

/** Emailed code plus a new password. It never signs anyone in; the user signs in afterwards. */
export async function completePasswordReset(
  adapter: StaffAuthAdapter | null,
  pending: AsyncExpiringStore<PendingSignIn>,
  pendingId: string | undefined,
  rawCode: string,
  newPassword: string,
  now: number = Date.now(),
): Promise<ResetResult> {
  let attempt;
  try { attempt = await pending.take(pendingId); }
  catch { return { ok: false, reason: "reset_unavailable" }; }
  if (!adapter) return { ok: false, reason: "signin_unavailable" };
  if (!attempt || attempt.deadline === undefined) return RESET_ENDED;
  const code = rawCode.replace(/[\s-]/g, "");
  if (!/^[0-9]{6}$/.test(code)) return holdReset(pending, attempt.transaction, attempt.deadline, now, "code_rejected");
  if (!usablePassword(newPassword)) return holdReset(pending, attempt.transaction, attempt.deadline, now, "password_rejected");
  let result;
  try { result = await adapter.completePasswordReset(attempt.transaction, code, newPassword); }
  catch { return RESET_ENDED; }
  if (result === "done") return { ok: true };
  if (result === "failed") return RESET_ENDED;
  return holdReset(pending, attempt.transaction, attempt.deadline, now, result);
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
