import type { PasswordResetResult, PasswordSignInResult, SignInStart, StaffAuthAdapter } from "../../src/lib/auth/adapter.ts";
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

  /** Synthetic accounts: email -> password, plus those still on a temporary password. */
  readonly passwords = new Map<string, string>();
  readonly temporary = new Set<string>();
  passwordCalls = 0;

  #tokens(email: string): PasswordSignInResult {
    const tokens = { subject: `synthetic-subject-${email}`, accessToken: `synthetic-${email}`, expiresAt: this.now() + 3_600_000 };
    this.issued.set(email, tokens);
    return { kind: "tokens", tokens };
  }

  async passwordSignIn(email: string, password: string): Promise<PasswordSignInResult> {
    this.passwordCalls++;
    if (this.passwords.get(email) !== password) return { kind: "failed" };
    return this.temporary.has(email) ? { kind: "new_password_required", transaction: `new-password:${email}` } : this.#tokens(email);
  }

  /** Synthetic policy: at least 8 characters. */
  async completeNewPassword(transaction: string, newPassword: string): Promise<PasswordSignInResult> {
    this.passwordCalls++;
    const email = transaction.startsWith("new-password:") ? transaction.slice(13) : "";
    if (!this.temporary.has(email)) return { kind: "failed" };
    if (newPassword.length < 8) return { kind: "password_rejected" };
    this.temporary.delete(email);
    this.passwords.set(email, newPassword);
    return this.#tokens(email);
  }

  /** Synthetic reset codes: email -> code. Unknown emails get a transaction and no code. */
  readonly resetCodes = new Map<string, string>();
  resetUnreachable = false;

  async requestPasswordReset(email: string): Promise<string | null> {
    this.passwordCalls++;
    if (this.resetUnreachable) return null;
    if (this.passwords.has(email)) this.resetCodes.set(email, "123456");
    return `reset:${email}`;
  }

  async completePasswordReset(transaction: string, code: string, newPassword: string): Promise<PasswordResetResult> {
    this.passwordCalls++;
    if (!transaction.startsWith("reset:")) return "failed";
    const email = transaction.slice(6);
    if (this.resetCodes.get(email) !== code) return "code_rejected";
    if (newPassword.length < 8) return "password_rejected";
    this.resetCodes.delete(email);
    this.passwords.set(email, newPassword);
    return "done";
  }
}
