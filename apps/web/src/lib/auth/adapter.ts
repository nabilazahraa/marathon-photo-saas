import type { StaffTokens } from "./session-store.ts";

/**
 * The seam where a staff identity provider plugs in (Cognito, decided later by the
 * project owner). The adapter runs on the server only and returns an API access token;
 * the dashboard keeps that token server-side.
 *
 * No production adapter exists yet. Without one, sign-in is unavailable: there is no
 * development bypass and no route that accepts a client-chosen identity.
 */
export interface SignInStart {
  /** Where to send the browser (the provider's authorization endpoint). */
  redirectUrl: string;
  /** Opaque per-attempt state (e.g. OAuth state and PKCE verifier), kept server-side. */
  transaction: string;
}

export interface StaffAuthAdapter {
  readonly name: string;
  startSignIn(callbackUrl: string): Promise<SignInStart>;
  /** Returns tokens only for a valid, matching callback; otherwise null. */
  completeSignIn(
    callback: URLSearchParams,
    transaction: string,
    callbackUrl: string,
  ): Promise<StaffTokens | null>;
}

interface AdapterSlot {
  adapter: StaffAuthAdapter | null;
}

const slot: AdapterSlot = ((globalThis as { __marathonAuthAdapter?: AdapterSlot })
  .__marathonAuthAdapter ??= { adapter: null });

export function getAuthAdapter(): StaffAuthAdapter | null {
  return slot.adapter;
}

/** Test-only injection, mirroring the API's refusal of injected identity adapters. */
export function installTestAuthAdapter(
  adapter: StaffAuthAdapter | null,
  env: Record<string, string | undefined> = process.env,
): void {
  if (env.NODE_ENV !== "test") throw new Error("Injected auth adapters are test-only");
  slot.adapter = adapter;
}
