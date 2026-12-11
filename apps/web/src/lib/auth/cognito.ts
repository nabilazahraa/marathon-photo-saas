import "server-only";
import { createHash, createHmac, createPublicKey, timingSafeEqual, verify, type JsonWebKey } from "node:crypto";
import type { PasswordResetResult, PasswordSignInResult, StaffAuthAdapter, SignInStart } from "./adapter.ts";
import type { CognitoConfig } from "./cognito-config.ts";
import { newOpaqueId, type StaffTokens } from "./session-store.ts";
import { cognitoClientSecret } from "./client-secret.ts";

type Claims = Record<string, unknown>;
type SigningKey = JsonWebKey & { kid?: string; alg?: string; use?: string };
type IdpReply = { ok: true; body: Claims } | { ok: false; error: string; status: number };
type IdpTarget = "InitiateAuth" | "RespondToAuthChallenge" | "ForgotPassword" | "ConfirmForgotPassword";
type SecretHash = (username: string) => { SECRET_HASH?: string };

const FAILED = { kind: "failed" } as const;

function object(value: unknown): Claims {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid authentication response");
  return value as Claims;
}

function equal(left: string, right: string): boolean {
  const a = Buffer.from(left);
  const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

/** Fixed-endpoint RS256 verification; no token-supplied URL or algorithm is trusted. */
export class CognitoAuthAdapter implements StaffAuthAdapter {
  readonly name = "cognito";
  readonly #config: CognitoConfig;
  readonly #fetch: typeof fetch;
  readonly #now: () => number;
  #keys: SigningKey[] = [];
  #keysExpireAt = 0;
  #lastKeysFetch = -Infinity;

  constructor(config: CognitoConfig, fetchImpl: typeof fetch = fetch, now: () => number = Date.now) {
    this.#config = config;
    this.#fetch = fetchImpl;
    this.#now = now;
  }

  #callback(callbackUrl: string): void {
    if (callbackUrl !== `${this.#config.webOrigin}/auth/callback`) throw new Error("Invalid callback configuration");
  }

  async startSignIn(callbackUrl: string): Promise<SignInStart> {
    this.#callback(callbackUrl);
    const state = newOpaqueId();
    const verifier = newOpaqueId();
    const nonce = newOpaqueId();
    const url = new URL("/oauth2/authorize", this.#config.domain);
    url.search = new URLSearchParams({
      response_type: "code", client_id: this.#config.clientId, redirect_uri: callbackUrl,
      scope: "openid email", state, nonce, code_challenge_method: "S256",
      code_challenge: createHash("sha256").update(verifier).digest("base64url"),
    }).toString();
    return { redirectUrl: url.toString(), transaction: JSON.stringify({ state, verifier, nonce, callbackUrl }) };
  }

  async #json(url: string, init: RequestInit): Promise<unknown> {
    const response = await this.#fetch(url, {
      ...init, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5_000),
    });
    if (!response.ok) throw new Error("Authentication service unavailable");
    // Token/JWKS bodies never reach logs, errors, the browser, or a persistent cache.
    return response.json();
  }

  async #claims(token: string, kind: "access" | "id"): Promise<Claims> {
    if (token.length > 32_768) throw new Error("Invalid token");
    const parts = token.split(".");
    if (parts.length !== 3 || parts.some((part) => !/^[A-Za-z0-9_-]+$/.test(part))) throw new Error("Invalid token");
    const [headerPart, claimsPart, signature] = parts as [string, string, string];
    const header = object(JSON.parse(Buffer.from(headerPart, "base64url").toString("utf8")));
    if (header.alg !== "RS256" || typeof header.kid !== "string" || !header.kid || header.crit !== undefined) throw new Error("Invalid token");
    const now = this.#now();
    if (now >= this.#keysExpireAt || (!this.#keys.some((key) => key.kid === header.kid) && now - this.#lastKeysFetch >= 10_000)) {
      this.#lastKeysFetch = now;
      const jwks = object(await this.#json(`${this.#config.issuer}/.well-known/jwks.json`, { headers: { Accept: "application/json" } }));
      if (!Array.isArray(jwks.keys) || jwks.keys.length > 20) throw new Error("Invalid signing keys");
      this.#keys = jwks.keys.map((key: unknown) => object(key) as SigningKey);
      this.#keysExpireAt = now + 5 * 60_000;
    }
    const keys = this.#keys.filter((key) => key.kid === header.kid && key.kty === "RSA" && key.alg === "RS256" && key.use === "sig");
    if (keys.length !== 1) throw new Error("Invalid signing key");
    const key = createPublicKey({ key: keys[0]!, format: "jwk" });
    if ((key.asymmetricKeyDetails?.modulusLength ?? 0) < 2048 ||
        !verify("RSA-SHA256", Buffer.from(`${headerPart}.${claimsPart}`), key, Buffer.from(signature, "base64url"))) throw new Error("Invalid signature");
    const claims = object(JSON.parse(Buffer.from(claimsPart, "base64url").toString("utf8")));
    const seconds = this.#now() / 1000;
    if (claims.iss !== this.#config.issuer || claims.token_use !== kind ||
        typeof claims.sub !== "string" || !claims.sub ||
        typeof claims.exp !== "number" || !Number.isFinite(claims.exp) || claims.exp <= seconds ||
        typeof claims.iat !== "number" || !Number.isFinite(claims.iat) || claims.iat > seconds || claims.iat >= claims.exp ||
        (claims.nbf !== undefined && (typeof claims.nbf !== "number" || claims.nbf > seconds))) throw new Error("Invalid claims");
    if (kind === "access" ? claims.client_id !== this.#config.clientId : claims.aud !== this.#config.clientId) throw new Error("Invalid client");
    return claims;
  }

  async completeSignIn(callback: URLSearchParams, transaction: string, callbackUrl: string): Promise<StaffTokens | null> {
    try {
      this.#callback(callbackUrl);
      const attempt = object(JSON.parse(transaction));
      const state = callback.get("state");
      const code = callback.get("code");
      if (callback.has("error") || callback.getAll("state").length !== 1 || callback.getAll("code").length !== 1 ||
          !state || !code || code.length > 4096 || typeof attempt.state !== "string" || !equal(state, attempt.state) ||
          typeof attempt.verifier !== "string" || typeof attempt.nonce !== "string" || attempt.callbackUrl !== callbackUrl) return null;
      const body = new URLSearchParams({ grant_type: "authorization_code", client_id: this.#config.clientId,
        code, code_verifier: attempt.verifier, redirect_uri: callbackUrl });
      const headers: Record<string, string> = { "Content-Type": "application/x-www-form-urlencoded", Accept: "application/json" };
      const secret = await cognitoClientSecret(this.#config);
      if (secret) {
        headers.Authorization = `Basic ${Buffer.from(`${this.#config.clientId}:${secret}`).toString("base64")}`;
      }
      const tokens = object(await this.#json(`${this.#config.domain}/oauth2/token`, { method: "POST", headers, body: body.toString() }));
      if (tokens.token_type !== "Bearer" || typeof tokens.access_token !== "string" || typeof tokens.id_token !== "string" ||
          typeof tokens.expires_in !== "number" || !Number.isFinite(tokens.expires_in) || tokens.expires_in <= 0) return null;
      // Cognito signs access and ID tokens with potentially different keys.
      const access = await this.#claims(tokens.access_token, "access");
      const identity = await this.#claims(tokens.id_token, "id");
      if (identity.sub !== access.sub || typeof identity.nonce !== "string" || !equal(identity.nonce, attempt.nonce) ||
          typeof access.scope !== "string" || !access.scope.split(" ").includes("openid")) return null;
      if (identity.at_hash !== undefined && identity.at_hash !== createHash("sha256").update(tokens.access_token).digest().subarray(0, 16).toString("base64url")) return null;
      return { accessToken: tokens.access_token, subject: access.sub as string,
        expiresAt: Math.min((access.exp as number) * 1000, (identity.exp as number) * 1000, this.#now() + tokens.expires_in * 1000) };
    } catch {
      return null;
    }
  }

  /** Cognito's public user-pool API on the fixed issuer host. Unsigned; no AWS credentials. */
  async #idp(target: IdpTarget, body: Record<string, unknown>): Promise<IdpReply> {
    const response = await this.#fetch(`${new URL(this.#config.issuer).origin}/`, {
      method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5_000),
      headers: { "Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": `AWSCognitoIdentityProviderService.${target}` },
      body: JSON.stringify(body),
    });
    if (response.ok) return { ok: true, body: object(await response.json()) };
    // Only the exception name is read; provider messages never leave this method.
    let error = "";
    try {
      const type = object(await response.json()).__type;
      if (typeof type === "string") error = type.split("#").pop() ?? "";
    } catch { /* An unreadable error body is an ordinary failure. */ }
    return { ok: false, error, status: response.status };
  }

  async #secretHash(): Promise<SecretHash> {
    const secret = await cognitoClientSecret(this.#config);
    return (username) => secret
      ? { SECRET_HASH: createHmac("sha256", secret).update(username + this.#config.clientId).digest("base64") }
      : {};
  }

  /** Tokens straight from the user-pool API get the same signature and claim checks. */
  async #issued(value: unknown): Promise<PasswordSignInResult> {
    const result = object(value);
    if (result.TokenType !== "Bearer" || typeof result.AccessToken !== "string" || typeof result.IdToken !== "string" ||
        typeof result.ExpiresIn !== "number" || !Number.isFinite(result.ExpiresIn) || result.ExpiresIn <= 0) return FAILED;
    const access = await this.#claims(result.AccessToken, "access");
    const identity = await this.#claims(result.IdToken, "id");
    if (identity.sub !== access.sub) return FAILED;
    return { kind: "tokens", tokens: { accessToken: result.AccessToken, subject: access.sub as string,
      expiresAt: Math.min((access.exp as number) * 1000, (identity.exp as number) * 1000, this.#now() + result.ExpiresIn * 1000) } };
  }

  /**
   * Choice-based sign-in (USER_AUTH) with the password factor. Cognito requires the
   * password in the first call when PASSWORD is the preferred challenge (verified against
   * the development pool, 11 December 2026). Every refusal is the same `failed`.
   */
  async passwordSignIn(email: string, password: string): Promise<PasswordSignInResult> {
    try {
      const hash = await this.#secretHash();
      const ClientId = this.#config.clientId;
      let reply = await this.#idp("InitiateAuth", { AuthFlow: "USER_AUTH", ClientId,
        AuthParameters: { USERNAME: email, PREFERRED_CHALLENGE: "PASSWORD", PASSWORD: password, ...hash(email) } });
      let answered = false;
      for (let step = 0; step < 2; step++) {
        if (!reply.ok) return FAILED;
        const { body } = reply;
        if (body.AuthenticationResult !== undefined) return await this.#issued(body.AuthenticationResult);
        const challenge = body.ChallengeName;
        const session = body.Session;
        if (typeof session !== "string" || !session || session.length > 4096) return FAILED;
        // The live pool sends an empty array here when a challenge has no parameters.
        const raw = body.ChallengeParameters;
        const parameters: Claims = raw && typeof raw === "object" && !Array.isArray(raw) ? raw as Claims : {};
        const id = parameters.USER_ID_FOR_SRP;
        const username = typeof id === "string" && id && id.length <= 128 ? id : email;
        if (challenge === "NEW_PASSWORD_REQUIRED") {
          return { kind: "new_password_required", transaction: JSON.stringify({ kind: "new_password", session, username }) };
        }
        // A pool may still ask for the factor explicitly; answer that once. MFA is off for
        // this pool, and any other challenge is refused rather than guessed at.
        if (answered || (challenge !== "PASSWORD" && challenge !== "SELECT_CHALLENGE")) return FAILED;
        answered = true;
        reply = await this.#idp("RespondToAuthChallenge", { ClientId, ChallengeName: challenge, Session: session,
          ChallengeResponses: { ...(challenge === "SELECT_CHALLENGE" ? { ANSWER: "PASSWORD" } : {}),
            USERNAME: username, PASSWORD: password, ...hash(username) } });
      }
      return FAILED;
    } catch {
      return FAILED;
    }
  }

  async completeNewPassword(transaction: string, newPassword: string): Promise<PasswordSignInResult> {
    try {
      const attempt = object(JSON.parse(transaction));
      if (attempt.kind !== "new_password" || typeof attempt.session !== "string" || !attempt.session ||
          typeof attempt.username !== "string" || !attempt.username) return FAILED;
      const hash = await this.#secretHash();
      const reply = await this.#idp("RespondToAuthChallenge", { ClientId: this.#config.clientId,
        ChallengeName: "NEW_PASSWORD_REQUIRED", Session: attempt.session,
        ChallengeResponses: { USERNAME: attempt.username, NEW_PASSWORD: newPassword, ...hash(attempt.username) } });
      if (!reply.ok) {
        return ["InvalidPasswordException", "PasswordHistoryPolicyViolationException"].includes(reply.error)
          ? { kind: "password_rejected" } : FAILED;
      }
      return reply.body.AuthenticationResult === undefined ? FAILED : await this.#issued(reply.body.AuthenticationResult);
    } catch {
      return FAILED;
    }
  }

  /**
   * Cognito emails the code itself. A refusal about the account (unknown, unverified,
   * rate limited) is hidden behind the same transaction as a success.
   */
  async requestPasswordReset(email: string): Promise<string | null> {
    try {
      const hash = (await this.#secretHash())(email).SECRET_HASH;
      const reply = await this.#idp("ForgotPassword", { ClientId: this.#config.clientId, Username: email,
        ...(hash ? { SecretHash: hash } : {}) });
      if (!reply.ok && reply.status >= 500) return null;
      return JSON.stringify({ kind: "reset", username: email });
    } catch {
      return null;
    }
  }

  async completePasswordReset(transaction: string, code: string, newPassword: string): Promise<PasswordResetResult> {
    try {
      const attempt = object(JSON.parse(transaction));
      if (attempt.kind !== "reset" || typeof attempt.username !== "string" || !attempt.username) return "failed";
      const hash = (await this.#secretHash())(attempt.username).SECRET_HASH;
      const reply = await this.#idp("ConfirmForgotPassword", { ClientId: this.#config.clientId, Username: attempt.username,
        ConfirmationCode: code, Password: newPassword, ...(hash ? { SecretHash: hash } : {}) });
      if (reply.ok) return "done";
      if (["CodeMismatchException", "ExpiredCodeException"].includes(reply.error)) return "code_rejected";
      if (["InvalidPasswordException", "PasswordHistoryPolicyViolationException"].includes(reply.error)) return "password_rejected";
      return "failed";
    } catch {
      return "failed";
    }
  }

  signOutUrl(): string {
    const url = new URL("/logout", this.#config.domain);
    url.search = new URLSearchParams({ client_id: this.#config.clientId, logout_uri: `${this.#config.webOrigin}/login` }).toString();
    return url.toString();
  }
}
