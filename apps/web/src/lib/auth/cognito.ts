import "server-only";
import { createHash, createPublicKey, timingSafeEqual, verify, type JsonWebKey } from "node:crypto";
import type { StaffAuthAdapter, SignInStart } from "./adapter.ts";
import type { CognitoConfig } from "./cognito-config.ts";
import { newOpaqueId, type StaffTokens } from "./session-store.ts";
import { cognitoClientSecret } from "./client-secret.ts";

type Claims = Record<string, unknown>;
type SigningKey = JsonWebKey & { kid?: string; alg?: string; use?: string };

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

  signOutUrl(): string {
    const url = new URL("/logout", this.#config.domain);
    url.search = new URLSearchParams({ client_id: this.#config.clientId, logout_uri: `${this.#config.webOrigin}/login` }).toString();
    return url.toString();
  }
}
