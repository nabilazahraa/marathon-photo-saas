import "server-only";
import { cookies } from "next/headers";
import { authCookiePolicy } from "../lib/auth/cookies.ts";
import type { PendingSignIn } from "../lib/auth/flow.ts";
import { ExpiringStore, SessionStore, type AsyncExpiringStore, type StaffSessionStore, type StaffSession } from "../lib/auth/session-store.ts";
import { DynamoExpiringStore, SessionStoreUnavailable, sessionAwsClients, sharedSessionConfig } from "../lib/auth/dynamodb-store.ts";
import { readCognitoConfig } from "../lib/auth/cognito-config.ts";

const policy = authCookiePolicy();
export const SESSION_COOKIE = policy.sessionName;
export const PENDING_COOKIE = policy.pendingName;

interface Stores {
  sessions: StaffSessionStore;
  pending: AsyncExpiringStore<PendingSignIn>;
}

function configuredStores(): Stores {
  const shared = sharedSessionConfig(process.env);
  if (shared && readCognitoConfig()) {
    const clients = sessionAwsClients();
    return {
      sessions: new SessionStore(Date.now, new DynamoExpiringStore<StaffSession>(shared, "session", clients)),
      pending: new DynamoExpiringStore<PendingSignIn>(shared, "pending", clients),
    };
  }
  if (process.env.NODE_ENV === "test" ||
      (process.env.MARATHON_WEB_SESSION_STORE === "memory-local" && readCognitoConfig())) {
    return { sessions: new SessionStore(), pending: new ExpiringStore<PendingSignIn>() };
  }
  const unavailable = async (): Promise<never> => { throw new SessionStoreUnavailable(); };
  return { sessions: { create: unavailable, get: unavailable, destroy: unavailable },
    pending: { put: unavailable, get: unavailable, take: unavailable, delete: unavailable } };
}

// One store per server process, kept across dev hot reloads.
export const stores: Stores = ((globalThis as { __marathonStores?: Stores }).__marathonStores ??= configuredStores());

export const cookieOptions = (maxAgeSeconds: number) =>
  ({
    ...policy.options,
    maxAge: maxAgeSeconds,
  }) as const;

export async function currentSession(): Promise<{ id: string; session: StaffSession } | null> {
  const id = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!id) return null;
  const session = await stores.sessions.get(id);
  return id && session ? { id, session } : null;
}
