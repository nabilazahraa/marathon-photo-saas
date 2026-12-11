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

/**
 * Outcome of an email and password attempt made from the dashboard's own sign-in form.
 * `failed` is deliberately one value: wrong password, unknown user and provider errors
 * must look the same to the browser.
 */
export type PasswordSignInResult =
  | { kind: "tokens"; tokens: StaffTokens }
  /** First sign-in with a temporary password. `transaction` stays server-side. */
  | { kind: "new_password_required"; transaction: string }
  /** The chosen new password broke the provider's password policy; the user may retry. */
  | { kind: "password_rejected" }
  | { kind: "failed" };

/** `code_rejected` and `password_rejected` may be retried with the same transaction. */
export type PasswordResetResult = "done" | "code_rejected" | "password_rejected" | "failed";

export interface StaffAuthAdapter {
  readonly name: string;
  /** Checks the credentials with the provider server-side. Neither value may be logged. */
  passwordSignIn(email: string, password: string): Promise<PasswordSignInResult>;
  /** Answers a `new_password_required` result using its transaction. */
  completeNewPassword(transaction: string, newPassword: string): Promise<PasswordSignInResult>;
  /**
   * Asks the provider to email a reset code. Returns a server-side transaction whether or
   * not the account exists, so the answer reveals nothing; null only when the provider
   * could not be reached.
   */
  requestPasswordReset(email: string): Promise<string | null>;
  completePasswordReset(transaction: string, code: string, newPassword: string): Promise<PasswordResetResult>;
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
