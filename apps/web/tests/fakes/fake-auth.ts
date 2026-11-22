import type { SignInStart, StaffAuthAdapter } from "../../src/lib/auth/adapter.ts";
import type { StaffTokens } from "../../src/lib/auth/session-store.ts";

/**
 * Synthetic, test-only identity provider. It lives under tests/ so it can never be bundled
 * into the dashboard, and the registry refuses it outside NODE_ENV=test.
 */
export class FakeAuthAdapter implements StaffAuthAdapter {
  readonly name = "fake";
  readonly issued = new Map<string, StaffTokens>();
  failNextStart = false;
  redirectBase = "https://idp.example.invalid/authorize";

  readonly now: () => number;

  constructor(now: () => number = Date.now) {
    this.now = now;
  }

  async startSignIn(callbackUrl: string): Promise<SignInStart> {
    if (this.failNextStart) throw new Error("synthetic start failure");
    const state = crypto.randomUUID();
    const url = new URL(this.redirectBase);
    url.searchParams.set("state", state);
    url.searchParams.set("redirect_uri", callbackUrl);
    return { redirectUrl: url.toString(), transaction: state };
  }

  /** Accepts `code=ok` with a matching state; everything else fails. */
  async completeSignIn(callback: URLSearchParams, transaction: string): Promise<StaffTokens | null> {
    if (callback.get("state") !== transaction || callback.get("code") !== "ok") return null;
    const tokens = { subject: `synthetic-subject-${transaction}`, accessToken: `synthetic-${transaction}`, expiresAt: this.now() + 3_600_000 };
    this.issued.set(transaction, tokens);
    return tokens;
  }
}
