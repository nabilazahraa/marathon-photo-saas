import assert from "node:assert/strict";
import { createHash, generateKeyPairSync, sign, type KeyObject } from "node:crypto";
import { describe, it, mock } from "node:test";
import { SecretsManagerClient } from "@aws-sdk/client-secrets-manager";
import { CognitoAuthAdapter } from "../src/lib/auth/cognito.ts";
import { getAuthAdapter } from "../src/lib/auth/adapter.ts";
import { readCognitoConfig, type CognitoConfig } from "../src/lib/auth/cognito-config.ts";
import { authCookiePolicy } from "../src/lib/auth/cookies.ts";
import { authorizeStaff } from "../src/lib/auth/authorize.ts";
import { beginSignIn, finishSignIn, type PendingSignIn } from "../src/lib/auth/flow.ts";
import { ExpiringStore, PENDING_MAX_AGE_MS, SessionStore, type StaffTokens } from "../src/lib/auth/session-store.ts";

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
  hostedSecret?: boolean;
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
  class ProviderAdapter extends CognitoAuthAdapter {
    override async startSignIn(url: string) {
      const start = await super.startSignIn(url);
      // Simulate what the provider sees in the authorization redirect, including
      // starts initiated through beginSignIn rather than this fixture's helper.
      nonce = new URL(start.redirectUrl).searchParams.get("nonce")!;
      return start;
    }
  }
  const adapter = new ProviderAdapter({ ...config, clientSecret: options.publicClient || options.hostedSecret ? undefined : config.clientSecret,
    clientSecretArn: options.hostedSecret ? "arn:aws:secretsmanager:us-east-1:000000000000:secret:marathon-photo/dev/cognito-web-client-AbCd12" : undefined }, fetchImpl, () => time);
  async function next() {
    const start = await adapter.startSignIn(callbackUrl);
    const params = new URL(start.redirectUrl).searchParams;
    nonce = params.get("nonce")!;
    const query = new URLSearchParams({ state: params.get("state")!, code: "synthetic-code" });
    return { start, params, query };
  }
  return { adapter, ...await next(), next, now: () => time, advance: (ms: number) => { time += ms; }, calls, issued: () => issued };
}

class CountingSessions extends SessionStore {
  creations = 0;
  override async create(tokens: StaffTokens) {
    const session = (await super.create(tokens));
    if (session) this.creations++;
    return session;
  }
}

describe("signed Cognito callbacks through the single-use flow", async () => {
  async function flow(options: Options = {}) {
    const f = await fixture(options);
    const pending = new ExpiringStore<PendingSignIn>(f.now);
    const sessions = new CountingSessions(f.now);
    const begun = await beginSignIn(f.adapter, pending, callbackUrl, f.now());
    assert.ok(begun.ok);
    const query = new URLSearchParams({ state: new URL(begun.redirectUrl).searchParams.get("state")!, code: "synthetic" });
    let authorizations = 0;
    const authorize = async () => { authorizations++; return true; };
    const finish = (params = query, check = authorize) => finishSignIn(
      f.adapter, pending, sessions, begun.pendingId, params, callbackUrl, check,
    );
    const exchanges = () => f.calls.filter((call) => call.url.endsWith("/oauth2/token")).length;
    return { ...f, pending, sessions, begun, query, finish, exchanges, authorizations: () => authorizations };
  }

  it("consumes success and refuses replay with the original pending cookie without a second session", async () => {
    const f = await flow();
    const success = await f.finish();
    assert.ok(success.ok);
    assert.equal(f.pending.size, 0);
    assert.equal(f.sessions.creations, 1);
    for (let i = 0; i < 3; i++) assert.deepEqual(await f.finish(), { ok: false, reason: "signin_failed" });
    assert.equal(f.exchanges(), 1);
    assert.equal(f.authorizations(), 1);
    assert.equal(f.sessions.creations, 1);
    assert.ok((await f.sessions.get(success.sessionId)));
  });

  it("consumes state before awaiting authorization, so concurrent replay cannot race", async () => {
    const f = await flow();
    let release!: (allowed: boolean) => void;
    let entered!: () => void;
    const reached = new Promise<void>((resolve) => { entered = resolve; });
    const gate = new Promise<boolean>((resolve) => { release = resolve; });
    const first = f.finish(f.query, async () => { entered(); return gate; });
    await reached;
    assert.equal(f.pending.size, 0);
    const replay = await f.finish();
    assert.equal(replay.ok, false);
    assert.equal(f.exchanges(), 1);
    assert.equal(f.sessions.creations, 0);
    release(true);
    assert.ok((await first).ok);
    assert.equal(f.sessions.creations, 1);
  });

  it("refuses a missing or unrecognized pending cookie without reaching the provider", async () => {
    const f = await flow();
    for (const id of [undefined, "invalid", "x".repeat(43)]) {
      const result = await finishSignIn(f.adapter, f.pending, f.sessions, id, f.query, callbackUrl, async () => true);
      assert.equal(result.ok, false);
    }
    assert.equal(f.sessions.creations, 0);
    assert.equal(f.exchanges(), 0);
  });

  for (const [label, change] of [
    ["missing state", (query: URLSearchParams) => query.delete("state")],
    ["empty state", (query: URLSearchParams) => query.set("state", "")],
    ["mismatched state", (query: URLSearchParams) => query.set("state", "forged")],
    ["duplicate state", (query: URLSearchParams) => query.append("state", query.get("state")!)],
    ["missing parameters", (query: URLSearchParams) => { query.delete("state"); query.delete("code"); }],
    ["provider denial", (query: URLSearchParams) => query.set("error", "access_denied")],
  ] as const) {
    it(`consumes ${label} and never exchanges or creates a session`, async () => {
      const f = await flow();
      const invalid = new URLSearchParams(f.query);
      change(invalid);
      assert.equal((await f.finish(invalid)).ok, false);
      assert.equal((await f.finish()).ok, false);
      assert.equal(f.pending.size, 0);
      assert.equal(f.sessions.creations, 0);
      assert.equal(f.exchanges(), 0);
      assert.equal(f.authorizations(), 0);
    });
  }

  for (const [offset, allowed] of [[PENDING_MAX_AGE_MS - 1, true], [PENDING_MAX_AGE_MS, false], [PENDING_MAX_AGE_MS + 1, false]] as const) {
    it(`enforces the unmodified pending deadline at offset ${offset}ms`, async () => {
      const f = await flow();
      assert.equal(f.begun.maxAgeSeconds, PENDING_MAX_AGE_MS / 1000);
      f.advance(offset);
      assert.equal((await f.finish()).ok, allowed);
      assert.equal(f.sessions.creations, allowed ? 1 : 0);
      assert.equal(f.exchanges(), allowed ? 1 : 0);
      assert.equal((await f.finish()).ok, false);
    });
  }

  it("refuses a token that expires while the API authorization check is pending", async () => {
    const f = await flow({ token: { expires_in: 1 } });
    const result = await f.finish(f.query, async () => { f.advance(1000); return true; });
    assert.equal(result.ok, false);
    assert.equal(f.sessions.creations, 0);
  });

  for (const deadline of ["access", "identity", "response"] as const) {
    it(`ends the session at the ${deadline} deadline using a controlled clock`, async () => {
      const short = now / 1000 + 60;
      const f = await flow(deadline === "access" ? { access: { exp: short } }
        : deadline === "identity" ? { identity: { exp: short } } : { token: { expires_in: 60 } });
      const result = await f.finish();
      assert.ok(result.ok);
      assert.equal(result.maxAgeSeconds, 60);
      f.advance(59_999);
      assert.ok((await f.sessions.get(result.sessionId)));
      f.advance(1);
      assert.equal((await f.sessions.get(result.sessionId)), null);
      assert.equal((await f.finish()).ok, false);
      assert.equal(f.sessions.creations, 1);
    });
  }
});

describe("Cognito authorization code adapter", async () => {
  it("exchanges with the runtime secret and fails closed before token exchange when secret access fails", async () => {
    const sdk = mock.method(SecretsManagerClient.prototype, "send", async (command: { input: { SecretId: string; VersionStage: string } }) => {
      assert.equal(command.input.VersionStage, "AWSCURRENT");
      return { ARN: command.input.SecretId, VersionStages: ["AWSCURRENT"],
        SecretString: JSON.stringify({ clientId: config.clientId, clientSecret: "synthetic-runtime" }) };
    });
    try {
      const f = await fixture({ hostedSecret: true });
      const badState = new URLSearchParams(f.query); badState.set("state", "wrong");
      assert.equal(await f.adapter.completeSignIn(badState, f.start.transaction, callbackUrl), null);
      assert.equal(sdk.mock.callCount(), 0);
      assert.ok(await f.adapter.completeSignIn(f.query, f.start.transaction, callbackUrl));
      assert.equal(new Headers(f.calls[0]!.init.headers).get("Authorization"), `Basic ${Buffer.from(`${config.clientId}:synthetic-runtime`).toString("base64")}`);
      sdk.mock.mockImplementation(async () => { throw new Error("synthetic provider credentials"); });
      const denied = await fixture({ hostedSecret: true });
      assert.equal(await denied.adapter.completeSignIn(denied.query, denied.start.transaction, callbackUrl), null);
      assert.equal(denied.calls.length, 0);
    } finally { sdk.mock.restore(); }
  });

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
    assert.deepEqual(tokens, { accessToken: f.issued(), subject: "synthetic-sub", expiresAt: now + 3600_000 });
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
    const id = (await pending.put({ transaction: f.start.transaction }, now + 60_000));
    let authorized = false;
    const result = await finishSignIn(f.adapter, pending, sessions, id, f.query, callbackUrl,
      async () => { authorized = true; return true; });
    assert.deepEqual(result, { ok: false, reason: "signin_failed" });
    assert.equal(authorized, false);
    assert.equal((await pending.get(id)), null);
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

describe("database authorization before session creation", async () => {
  // P6-014: one viewer call answers memberships and platform-admin status.
  for (const [label, status, platformAdmin, items, allowed] of [
    ["unknown or disabled identity", 401, false, [], false],
    ["no memberships or grant", 200, false, [], false],
    ["invited or revoked membership omitted by API", 200, false, [], false],
    ["active photographer", 200, false, [{ organizationId: "org", organizationName: "Synthetic", role: "photographer" }], true],
    ["database platform admin with no tenant membership", 200, true, [], true],
    ["API unavailable", 503, false, [], false],
  ] as const) {
    it(label, async () => {
      const f = await fixture();
      const pending = new ExpiringStore<PendingSignIn>(() => now);
      const sessions = new CountingSessions(() => now);
      const begun = await beginSignIn(f.adapter, pending, callbackUrl, now);
      assert.ok(begun.ok);
      const query = new URLSearchParams({ state: new URL(begun.redirectUrl).searchParams.get("state")!, code: "synthetic" });
      const pendingId = begun.pendingId;
      const apiFetch: typeof fetch = async (input, init) => {
        assert.equal(new Headers(init?.headers).get("Authorization"), `Bearer ${f.issued()}`);
        if (new URL(String(input)).pathname === "/v1/organizer/viewer") {
          return Response.json({ platformAdmin, organizations: items }, { status });
        }
        return Response.json({ items: [] }, { status }); // own invitations: none
      };
      const result = await finishSignIn(f.adapter, pending, sessions, pendingId, query, callbackUrl,
        (tokens) => authorizeStaff(tokens, "http://127.0.0.1:8000", apiFetch));
      assert.equal(result.ok, allowed);
      assert.equal(sessions.creations, allowed ? 1 : 0);
      if (result.ok) assert.ok((await sessions.get(result.sessionId)));
      assert.equal((await finishSignIn(f.adapter, pending, sessions, pendingId, query, callbackUrl, async () => true)).ok, false);
    });
  }
});

describe("local configuration and cookies", async () => {
  const env = { MARATHON_ENVIRONMENT: "development", MARATHON_WEB_SESSION_STORE: "memory-local",
    MARATHON_WEB_ORIGIN: config.webOrigin, MARATHON_API_BASE_URL: "http://127.0.0.1:8000",
    MARATHON_COGNITO_ISSUER: config.issuer, MARATHON_COGNITO_CLIENT_ID: config.clientId, MARATHON_COGNITO_DOMAIN: config.domain };
  it("requires an explicit local session option, loopback services and trusted configuration", async () => {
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
  it("uses HTTP cookies only for explicit local development; otherwise keeps __Host secure cookies", async () => {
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
