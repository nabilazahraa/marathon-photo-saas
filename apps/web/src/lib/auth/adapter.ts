import "server-only";
import { CognitoAuthAdapter } from "./cognito.ts";
import { readCognitoConfig } from "./cognito-config.ts";
import type { StaffTokens } from "./session-store.ts";

/**
 * The seam where the Cognito staff identity provider plugs in.
 * The adapter runs on the server only and returns an API access token;
 * the dashboard keeps that token server-side.
 *
 * Missing or unsafe configuration disables sign-in; there is no identity bypass.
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
  signOutUrl?(): string;
}

interface AdapterSlot {
  adapter: StaffAuthAdapter | null;
}

const slot: AdapterSlot = ((globalThis as { __marathonAuthAdapter?: AdapterSlot })
  .__marathonAuthAdapter ??= { adapter: null });

let configured: { fingerprint: string; adapter: StaffAuthAdapter } | undefined;

export function getAuthAdapter(env: Record<string, string | undefined> = process.env): StaffAuthAdapter | null {
  if (env.NODE_ENV === "test" && slot.adapter) return slot.adapter;
  const config = readCognitoConfig(env);
  if (!config) return null;
  const fingerprint = JSON.stringify(config);
  if (configured?.fingerprint !== fingerprint) configured = { fingerprint, adapter: new CognitoAuthAdapter(config) };
  return configured.adapter;
}

/** Test-only injection, mirroring the API's refusal of injected identity adapters. */
export function installTestAuthAdapter(
  adapter: StaffAuthAdapter | null,
  env: Record<string, string | undefined> = process.env,
): void {
  if (env.NODE_ENV !== "test") throw new Error("Injected auth adapters are test-only");
  slot.adapter = adapter;
}
