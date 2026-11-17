import "server-only";
import { cookies } from "next/headers";
import { authCookiePolicy } from "../lib/auth/cookies.ts";
import type { PendingSignIn } from "../lib/auth/flow.ts";
import { ExpiringStore, SessionStore, type StaffSession } from "../lib/auth/session-store.ts";

const policy = authCookiePolicy();
export const SESSION_COOKIE = policy.sessionName;
export const PENDING_COOKIE = policy.pendingName;

interface Stores {
  sessions: SessionStore;
  pending: ExpiringStore<PendingSignIn>;
}

// One store per server process, kept across dev hot reloads.
export const stores: Stores = ((globalThis as { __marathonStores?: Stores }).__marathonStores ??= {
  sessions: new SessionStore(),
  pending: new ExpiringStore<PendingSignIn>(),
});

export const cookieOptions = (maxAgeSeconds: number) =>
  ({
    ...policy.options,
    maxAge: maxAgeSeconds,
  }) as const;

export async function currentSession(): Promise<{ id: string; session: StaffSession } | null> {
  const id = (await cookies()).get(SESSION_COOKIE)?.value;
  const session = stores.sessions.get(id);
  return id && session ? { id, session } : null;
}
