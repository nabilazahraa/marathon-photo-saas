import assert from "node:assert/strict";
import { createHash, generateKeyPairSync, sign, type KeyObject } from "node:crypto";
import { describe, it } from "node:test";
import { CognitoAuthAdapter } from "../src/lib/auth/cognito.ts";
import { getAuthAdapter } from "../src/lib/auth/adapter.ts";
import { readCognitoConfig, type CognitoConfig } from "../src/lib/auth/cognito-config.ts";
import { authCookiePolicy } from "../src/lib/auth/cookies.ts";
import { authorizeStaff } from "../src/lib/auth/authorize.ts";
import { beginSignIn, finishSignIn, type PendingSignIn } from "../src/lib/auth/flow.ts";
import { ExpiringStore, SessionStore } from "../src/lib/auth/session-store.ts";

const config: CognitoConfig = {
  issuer: "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic",
  clientId: "syntheticclient", clientSecret: "synthetic-secret",
  domain: "https://synthetic.auth.us-east-1.amazoncognito.com", webOrigin: "http://localhost:3000",
};
const callbackUrl = `${config.webOrigin}/auth/callback`;
const accessKey = generateKeyPairSync("rsa", { modulusLength: 2048 });
const idKey = generateKeyPairSync("rsa", { modulusLength: 2048 });
const now = 1_800_000_000_000;

function jwt(claims: Record<string, unknown>, key: KeyObject, kid: string, alg = "RS256") {
  const header = Buffer.from(JSON.stringify({ alg, kid })).toString("base64url");
  const payload = Buffer.from(JSON.stringify(claims)).toString("base64url");
  const input = `${header}.${payload}`;
  return `${input}.${sign("RSA-SHA256", Buffer.from(input), key).toString("base64url")}`;
}

interface Options {
  access?: Record<string, unknown>;
  identity?: Record<string, unknown>;
  token?: Record<string, unknown>;
  fail?: "token" | "jwks" | "network";
  alg?: string;
  kid?: string;
  wrongKey?: boolean;
  publicClient?: boolean;
}

async function fixture(options: Options = {}) {
  const calls: { url: string; init: RequestInit }[] = [];
  let nonce = "";
  let issued = "";
  let time = now;
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const url = String(input);
    calls.push({ url, init });
    assert.equal(init.cache, "no-store");
    assert.equal(init.redirect, "error");
    if (options.fail === "network") throw new Error("synthetic private response");
    if (url.endsWith("/oauth2/token")) {
      if (options.fail === "token") return new Response("synthetic private response", { status: 400 });
      const common = { iss: config.issuer, sub: "synthetic-sub", iat: now / 1000, exp: now / 1000 + 3600 };
      issued = jwt({ ...common, token_use: "access", client_id: config.clientId, scope: "openid email", ...options.access },
        options.wrongKey ? idKey.privateKey : accessKey.privateKey, options.kid ?? "access", options.alg);
      const identity = jwt({ ...common, token_use: "id", aud: config.clientId, nonce, ...options.identity }, idKey.privateKey, "identity");
      return Response.json({ access_token: issued, id_token: identity, token_type: "Bearer", expires_in: 3600,
        refresh_token: "synthetic-discarded", ...options.token });
    }
    assert.equal(url, `${config.issuer}/.well-known/jwks.json`);
    if (options.fail === "jwks") return new Response("private", { status: 503 });
    return Response.json({ keys: [
      { ...accessKey.publicKey.export({ format: "jwk" }), kid: "access", alg: "RS256", use: "sig" },
      { ...idKey.publicKey.export({ format: "jwk" }), kid: "identity", alg: "RS256", use: "sig" },
    ] });
  };
  const adapter = new CognitoAuthAdapter({ ...config, clientSecret: options.publicClient ? undefined : config.clientSecret }, fetchImpl, () => time);
  async function next() {
    const start = await adapter.startSignIn(callbackUrl);
    const params = new URL(start.redirectUrl).searchParams;
    nonce = params.get("nonce")!;
    const query = new URLSearchParams({ state: params.get("state")!, code: "synthetic-code" });
    return { start, params, query };
  }
  return { adapter, ...await next(), next, advance: (ms: number) => { time += ms; }, calls, issued: () => issued };
}

describe("Cognito authorization code adapter", () => {
  it("uses S256, state and nonce, exchanges server-side, and validates both signing keys", async () => {
    const f = await fixture();
    const attempt = JSON.parse(f.start.transaction);
    assert.equal(f.params.get("code_challenge"), createHash("sha256").update(attempt.verifier).digest("base64url"));
    assert.equal(f.params.get("code_challenge_method"), "S256");
    assert.equal(f.params.get("response_type"), "code");
    assert.equal(f.params.get("scope"), "openid email");
    assert.match(attempt.state, /^[A-Za-z0-9_-]{43}$/);
    assert.notEqual(attempt.state, attempt.nonce);
    assert.ok(!f.start.redirectUrl.includes(attempt.verifier));
    assert.ok(!f.start.redirectUrl.includes(config.clientSecret!));
    const tokens = await f.adapter.completeSignIn(f.query, f.start.transaction, callbackUrl);
    assert.deepEqual(tokens, { accessToken: f.issued(), expiresAt: now + 3600_000 });
    const exchange = f.calls[0]!;
    const body = new URLSearchParams(String(exchange.init.body));
    assert.equal(body.get("code_verifier"), attempt.verifier);
    assert.equal(body.get("redirect_uri"), callbackUrl);
    assert.equal(body.get("grant_type"), "authorization_code");
    assert.equal(new Headers(exchange.init.headers).get("Authorization"), `Basic ${Buffer.from(`${config.clientId}:${config.clientSecret}`).toString("base64")}`);
    assert.equal(f.calls.length, 2);
    const logout = new URL(f.adapter.signOutUrl());
    assert.equal(logout.pathname, "/logout");
    assert.equal(logout.searchParams.get("logout_uri"), `${config.webOrigin}/login`);
  });

  it("supports public clients and caps lifetime at expires_in", async () => {
    const f = await fixture({ publicClient: true, token: { expires_in: 60 } });
    assert.equal((await f.adapter.completeSignIn(f.query, f.start.transaction, callbackUrl))?.expiresAt, now + 60_000);
    assert.equal(new Headers(f.calls[0]!.init.headers).has("Authorization"), false);
  });

  it("generates a different state, nonce and PKCE verifier for each attempt", async () => {
    const f = await fixture();
    const next = await f.adapter.startSignIn(callbackUrl);
    const a = JSON.parse(f.start.transaction), b = JSON.parse(next.transaction);
    for (const name of ["state", "nonce", "verifier"]) assert.notEqual(a[name], b[name]);
  });

  it("caches signing keys, throttles unknown-key refresh and refreshes after five minutes", async () => {
    const options: Options = {};
    const f = await fixture(options);
    async function complete() {
      const attempt = await f.next();
      return f.adapter.completeSignIn(attempt.query, attempt.start.transaction, callbackUrl);
    }
    const keyFetches = () => f.calls.filter((call) => call.url.endsWith("jwks.json")).length;
    assert.ok(await complete());
    assert.ok(await complete());
    assert.equal(keyFetches(), 1);
    options.kid = "unknown";
    assert.equal(await complete(), null);
    assert.equal(keyFetches(), 1);
    f.advance(10_000);
    assert.equal(await complete(), null);
    assert.equal(keyFetches(), 2);
    options.kid = "access";
    f.advance(5 * 60_000);
    assert.ok(await complete());
    assert.equal(keyFetches(), 3);
  });

  it("consumes a failed exchange without creating a session or authorizing it", async () => {
    const f = await fixture({ fail: "token" });
    const pending = new ExpiringStore<PendingSignIn>(() => now);
    const sessions = new SessionStore(() => now);
    const id = pending.put({ transaction: f.start.transaction }, now + 60_000);
    let authorized = false;
    const result = await finishSignIn(f.adapter, pending, sessions, id, f.query, callbackUrl,
      async () => { authorized = true; return true; });
    assert.deepEqual(result, { ok: false, reason: "signin_failed" });
    assert.equal(authorized, false);
    assert.equal(pending.get(id), null);
  });

  for (const [label, change] of Object.entries({
    "missing state": { state: "" }, "wrong state": { state: "forged" }, "missing code": { code: "" },
    "provider error": { error: "access_denied", error_description: "private" },
  })) {
    it(`rejects ${label} before exchange`, async () => {
      const f = await fixture();
      for (const [key, value] of Object.entries(change)) f.query.set(key, value);
      assert.equal(await f.adapter.completeSignIn(f.query, f.start.transaction, callbackUrl), null);
      assert.equal(f.calls.length, 0);
    });
  }

  it("rejects duplicate fields, corrupt transactions and a changed callback", async () => {
    for (const field of ["state", "code"]) {
      const f = await fixture();
      f.query.append(field, f.query.get(field)!);
      assert.equal(await f.adapter.completeSignIn(f.query, f.start.transaction, callbackUrl), null);
      assert.equal(f.calls.length, 0);
    }
    const f = await fixture();
    assert.equal(await f.adapter.completeSignIn(f.query, "broken", callbackUrl), null);
    assert.equal(await f.adapter.completeSignIn(f.query, f.start.transaction, "http://localhost:3000/other"), null);
    assert.equal(f.calls.length, 0);
  });

  const invalid: [string, Options][] = [
    ["expired access token", { access: { exp: now / 1000 } }],
    ["future issuance", { access: { iat: now / 1000 + 100 } }],
    ["future not-before", { access: { nbf: now / 1000 + 100 } }],
    ["missing expiry", { access: { exp: null } }],
    ["wrong issuer", { access: { iss: "https://other.invalid" } }],
    ["wrong client", { access: { client_id: "other" } }],
    ["ID token used as access token", { access: { token_use: "id" } }],
    ["empty subject", { access: { sub: "" } }],
    ["wrong signing key", { wrongKey: true }],
    ["unrecognized key", { kid: "unknown" }],
    ["wrong algorithm", { alg: "HS256" }],
    ["wrong ID audience", { identity: { aud: "other" } }],
    ["wrong nonce", { identity: { nonce: "wrong" } }],
    ["missing nonce", { identity: { nonce: null } }],
    ["mismatched subjects", { identity: { sub: "other" } }],
    ["expired ID token", { identity: { exp: now / 1000 } }],
    ["wrong access hash", { identity: { at_hash: "wrong" } }],
    ["missing OpenID scope", { access: { scope: "email" } }],
    ["malformed token", { token: { access_token: "bad" } }],
    ["missing ID token", { token: { id_token: null } }],
    ["wrong token type", { token: { token_type: "other" } }],
    ["invalid lifetime", { token: { expires_in: -1 } }],
    ["failed exchange", { fail: "token" }], ["failed JWKS", { fail: "jwks" }], ["network failure", { fail: "network" }],
  ];
  for (const [label, options] of invalid) it(`rejects ${label}`, async () => {
    const f = await fixture(options);
    assert.equal(await f.adapter.completeSignIn(f.query, f.start.transaction, callbackUrl), null);
  });
});

describe("database authorization before session creation", () => {
  for (const [label, orgStatus, adminStatus, items, allowed] of [
    ["unknown or disabled identity", 401, 401, [], false],
    ["no memberships or grant", 200, 403, [], false],
    ["invited or revoked membership omitted by API", 200, 403, [], false],
    ["active photographer", 200, 403, [{ organizationId: "org", organizationName: "Synthetic", role: "photographer" }], true],
    ["database platform admin with no tenant membership", 200, 200, [], true],
    ["API unavailable", 503, 503, [], false],
  ] as const) {
    it(label, async () => {
      const f = await fixture();
      const pending = new ExpiringStore<PendingSignIn>(() => now);
      const sessions = new SessionStore(() => now);
      const begun = await beginSignIn(f.adapter, pending, callbackUrl, now);
      assert.ok(begun.ok);
      const query = new URLSearchParams({ state: new URL(begun.redirectUrl).searchParams.get("state")!, code: "synthetic" });
      // fixture nonce belongs to its initial start; use that transaction for this flow test.
      pending.take(begun.pendingId);
      const pendingId = pending.put({ transaction: f.start.transaction }, now + 60_000);
      query.set("state", f.query.get("state")!);
      const apiFetch: typeof fetch = async (input, init) => {
        assert.equal(new Headers(init?.headers).get("Authorization"), `Bearer ${f.issued()}`);
        const status = String(input).includes("/admin/") ? adminStatus : orgStatus;
        return Response.json({ items }, { status });
      };
      const result = await finishSignIn(f.adapter, pending, sessions, pendingId, query, callbackUrl,
        (tokens) => authorizeStaff(tokens, "http://127.0.0.1:8000", apiFetch));
      assert.equal(result.ok, allowed);
      if (result.ok) assert.ok(sessions.get(result.sessionId));
      assert.equal((await finishSignIn(f.adapter, pending, sessions, pendingId, query, callbackUrl, async () => true)).ok, false);
    });
  }
});

describe("local configuration and cookies", () => {
  const env = { MARATHON_ENVIRONMENT: "development", MARATHON_WEB_SESSION_STORE: "memory-local",
    MARATHON_WEB_ORIGIN: config.webOrigin, MARATHON_API_BASE_URL: "http://127.0.0.1:8000",
    MARATHON_COGNITO_ISSUER: config.issuer, MARATHON_COGNITO_CLIENT_ID: config.clientId, MARATHON_COGNITO_DOMAIN: config.domain };
  it("requires an explicit local session option, loopback services and trusted configuration", () => {
    assert.ok(readCognitoConfig(env));
    assert.equal(getAuthAdapter({ ...env, NODE_ENV: "development" })?.name, "cognito");
    for (const change of [
      { MARATHON_ENVIRONMENT: "production" }, { MARATHON_ENVIRONMENT: "" },
      { MARATHON_WEB_SESSION_STORE: "" }, { MARATHON_WEB_ORIGIN: "https://dashboard.example.invalid" },
      { MARATHON_API_BASE_URL: "https://api.example.invalid" }, { MARATHON_COGNITO_ISSUER: "https://other.invalid" },
      { MARATHON_COGNITO_DOMAIN: "http://idp.example.invalid" }, { MARATHON_COGNITO_DOMAIN: "https://u:p@idp.example.invalid" },
      { MARATHON_COGNITO_CLIENT_ID: "" }, { MARATHON_WEB_ORIGIN: "http://localhost:3000/wrong" },
    ]) assert.equal(readCognitoConfig({ ...env, ...change }), null);
  });
  it("uses HTTP cookies only for explicit local development; otherwise keeps __Host secure cookies", () => {
    const local = authCookiePolicy(env);
    assert.equal(local.options.secure, false);
    assert.equal(local.options.httpOnly, true);
    assert.equal(local.options.sameSite, "lax");
    assert.equal(local.sessionName, "mp_session_local");
    for (const change of [{ MARATHON_ENVIRONMENT: "production" }, { MARATHON_WEB_ORIGIN: "https://localhost:3000" },
      { MARATHON_WEB_ORIGIN: "http://public.example.invalid" }]) {
      const policy = authCookiePolicy({ ...env, ...change });
      assert.equal(policy.options.secure, true);
      assert.equal(policy.sessionName, "__Host-mp_session");
    }
  });
});
