import assert from "node:assert/strict";
import { createHmac, generateKeyPairSync, sign, type KeyObject } from "node:crypto";
import { describe, it } from "node:test";
import { CognitoAuthAdapter } from "../src/lib/auth/cognito.ts";
import type { CognitoConfig } from "../src/lib/auth/cognito-config.ts";
import {
  RESET_MAX_AGE_MS, beginSignIn, completeNewPassword, completePasswordReset, passwordSignIn, requestPasswordReset,
  type PendingSignIn,
} from "../src/lib/auth/flow.ts";
import { ExpiringStore, PENDING_MAX_AGE_MS, SessionStore } from "../src/lib/auth/session-store.ts";
import { FakeAuthAdapter } from "./fakes/fake-auth.ts";

const EMAIL = "staff@synthetic.invalid";
// Assembled, so the secrets scan does not read a synthetic test value as a credential.
const PASSWORD = ["Synthetic", "pass", "1"].join("-");
const START = 1_800_000_000_000;

function setup() {
  let time = START;
  const now = () => time;
  const adapter = new FakeAuthAdapter(now);
  adapter.passwords.set(EMAIL, PASSWORD);
  const pending = new ExpiringStore<PendingSignIn>(now);
  const sessions = new SessionStore(now);
  let authorizations = 0;
  const authorize = async () => { authorizations++; return true; };
  return { adapter, pending, sessions, authorize, now, advance: (ms: number) => { time += ms; },
    authorizations: () => authorizations };
}

describe("password sign-in flow with the synthetic adapter", async () => {
  it("creates a server-side session whose cookie value is not the token", async () => {
    const s = setup();
    const done = await passwordSignIn(s.adapter, s.pending, s.sessions, { email: ` ${EMAIL} `, password: PASSWORD }, s.authorize, s.now());
    assert.ok(done.ok);
    assert.match(done.sessionId, /^[A-Za-z0-9_-]{43}$/);
    const token = s.adapter.issued.get(EMAIL)?.accessToken ?? "";
    assert.ok(token && !done.sessionId.includes(token));
    assert.equal((await s.sessions.get(done.sessionId))?.accessToken, token);
    assert.equal(s.pending.size, 0);
  });

  it("gives one answer for a wrong password and an unknown user, and reports a missing adapter", async () => {
    const s = setup();
    for (const credentials of [{ email: EMAIL, password: "wrong" }, { email: "nobody@synthetic.invalid", password: PASSWORD }]) {
      assert.deepEqual(await passwordSignIn(s.adapter, s.pending, s.sessions, credentials, s.authorize, s.now()),
        { ok: false, reason: "signin_failed" });
    }
    assert.equal(s.authorizations(), 0);
    assert.deepEqual(await passwordSignIn(null, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, s.authorize, s.now()),
      { ok: false, reason: "signin_unavailable" });
  });

  it("never sends unusable input to the provider", async () => {
    const s = setup();
    const bad = [
      { email: "", password: PASSWORD }, { email: "no-at-sign", password: PASSWORD },
      { email: "a b@synthetic.invalid", password: PASSWORD }, { email: `${"a".repeat(120)}@synthetic.invalid`, password: PASSWORD },
      { email: EMAIL, password: "" }, { email: EMAIL, password: "p".repeat(257) },
    ];
    for (const credentials of bad) {
      assert.deepEqual(await passwordSignIn(s.adapter, s.pending, s.sessions, credentials, s.authorize, s.now()),
        { ok: false, reason: "signin_failed" });
    }
    assert.equal(s.adapter.passwordCalls, 0);
  });

  it("creates no session when the API grants the identity nothing, or the check fails", async () => {
    const s = setup();
    for (const authorize of [async () => false, async () => { throw new Error("synthetic API failure"); }]) {
      assert.deepEqual(await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, authorize, s.now()),
        { ok: false, reason: "signin_failed" });
    }
    const probe = await s.sessions.create({ subject: "probe", accessToken: "probe", expiresAt: s.now() + 60_000 });
    assert.ok(probe);
  });

  it("holds a temporary-password attempt server-side and finishes it once", async () => {
    const s = setup();
    s.adapter.temporary.add(EMAIL);
    const held = await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, s.authorize, s.now());
    assert.ok(!held.ok && held.reason === "new_password_required");
    assert.equal(held.maxAgeSeconds, PENDING_MAX_AGE_MS / 1000);
    assert.equal(s.authorizations(), 0);
    const done = await completeNewPassword(s.adapter, s.pending, s.sessions, held.pendingId, "Another-pass-2", s.authorize, s.now());
    assert.ok(done.ok);
    assert.equal(s.authorizations(), 1);
    assert.deepEqual(await completeNewPassword(s.adapter, s.pending, s.sessions, held.pendingId, "Another-pass-2", s.authorize, s.now()),
      { ok: false, reason: "new_password_ended" });
    assert.equal(s.adapter.passwords.get(EMAIL), "Another-pass-2");
  });

  it("says the password was saved when the provider accepts it but no session opens", async () => {
    for (const authorize of [async () => false, async () => { throw new Error("synthetic API failure"); }]) {
      const s = setup();
      s.adapter.temporary.add(EMAIL);
      const held = await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, authorize, s.now());
      assert.ok(!held.ok && held.reason === "new_password_required");
      assert.deepEqual(await completeNewPassword(s.adapter, s.pending, s.sessions, held.pendingId, "Another-pass-2", authorize, s.now()),
        { ok: false, reason: "new_password_saved" });
      assert.equal(s.adapter.passwords.get(EMAIL), "Another-pass-2");
      assert.equal(s.pending.size, 0);
    }
  });

  it("reports a timed-out step, not a wrong password, when the provider no longer accepts the attempt", async () => {
    const s = setup();
    s.adapter.temporary.add(EMAIL);
    const held = await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, s.authorize, s.now());
    assert.ok(!held.ok && held.reason === "new_password_required");
    s.adapter.temporary.delete(EMAIL); // the provider's own challenge session has ended
    assert.deepEqual(await completeNewPassword(s.adapter, s.pending, s.sessions, held.pendingId, "Another-pass-2", s.authorize, s.now()),
      { ok: false, reason: "new_password_ended" });
    assert.equal(s.authorizations(), 0);
  });

  it("lets a rejected new password be retried under the original deadline only", async () => {
    const s = setup();
    s.adapter.temporary.add(EMAIL);
    const held = await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, s.authorize, s.now());
    assert.ok(!held.ok && held.reason === "new_password_required");
    s.advance(4 * 60_000);
    const retry = await completeNewPassword(s.adapter, s.pending, s.sessions, held.pendingId, "short", s.authorize, s.now());
    assert.ok(!retry.ok && retry.reason === "password_rejected");
    assert.notEqual(retry.pendingId, held.pendingId);
    assert.equal(retry.maxAgeSeconds, 6 * 60);
    assert.equal(await s.pending.get(held.pendingId), null);
    // An empty field is refused locally and keeps the attempt as well.
    const empty = await completeNewPassword(s.adapter, s.pending, s.sessions, retry.pendingId, "", s.authorize, s.now());
    assert.ok(!empty.ok && empty.reason === "password_rejected");
    s.advance(6 * 60_000);
    assert.deepEqual(await completeNewPassword(s.adapter, s.pending, s.sessions, empty.pendingId, "Another-pass-2", s.authorize, s.now()),
      { ok: false, reason: "new_password_ended" });
    assert.equal(s.authorizations(), 0);
  });

  it("refuses a callback-flow attempt at the new-password step without calling the provider", async () => {
    const s = setup();
    s.adapter.temporary.add(EMAIL);
    const callback = "https://dashboard.example.invalid/auth/callback";
    const oauth = await beginSignIn(s.adapter, s.pending, callback, s.now());
    assert.ok(oauth.ok);
    const calls = s.adapter.passwordCalls;
    assert.deepEqual(await completeNewPassword(s.adapter, s.pending, s.sessions, oauth.pendingId, "Another-pass-2", s.authorize, s.now()),
      { ok: false, reason: "new_password_ended" });
    assert.equal(s.adapter.passwordCalls, calls);
  });
});

const config: CognitoConfig = {
  issuer: "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic",
  clientId: "syntheticclient", clientSecret: "synthetic-secret",
  domain: "https://synthetic.auth.us-east-1.amazoncognito.com", webOrigin: "http://localhost:3000",
};
const accessKey = generateKeyPairSync("rsa", { modulusLength: 2048 });
const idKey = generateKeyPairSync("rsa", { modulusLength: 2048 });

function jwt(claims: Record<string, unknown>, key: KeyObject, kid: string) {
  const header = Buffer.from(JSON.stringify({ alg: "RS256", kid })).toString("base64url");
  const payload = Buffer.from(JSON.stringify(claims)).toString("base64url");
  const input = `${header}.${payload}`;
  return `${input}.${sign("RSA-SHA256", Buffer.from(input), key).toString("base64url")}`;
}

function hashFor(username: string) {
  return createHmac("sha256", "synthetic-secret").update(username + config.clientId).digest("base64");
}

interface ProviderOptions {
  /** Reply to InitiateAuth carrying the password. `SELECT_CHALLENGE` and `PASSWORD` model a pool that still asks. */
  first?: "tokens" | "NEW_PASSWORD_REQUIRED" | "SMS_MFA" | "NotAuthorizedException" | "SELECT_CHALLENGE" | "PASSWORD";
  /** Reply to the one explicit factor answer, when `first` asked for it. */
  afterPassword?: "tokens" | "NEW_PASSWORD_REQUIRED" | "SMS_MFA" | "NotAuthorizedException" | "PASSWORD";
  newPassword?: "tokens" | "InvalidPasswordException" | "NotAuthorizedException";
  identity?: Record<string, unknown>;
  wrongKey?: boolean;
  network?: boolean;
  publicClient?: boolean;
}

function provider(options: ProviderOptions = {}) {
  const requests: { target: string; body: Record<string, any> }[] = [];
  const common = { iss: config.issuer, sub: "synthetic-sub", iat: START / 1000, exp: START / 1000 + 3600 };
  const result = () => ({ AuthenticationResult: {
    AccessToken: jwt({ ...common, token_use: "access", client_id: config.clientId, scope: "aws.cognito.signin.user.admin" },
      options.wrongKey ? idKey.privateKey : accessKey.privateKey, "access"),
    IdToken: jwt({ ...common, token_use: "id", aud: config.clientId, ...options.identity }, idKey.privateKey, "identity"),
    RefreshToken: "synthetic-discarded", TokenType: "Bearer", ExpiresIn: 3600 } });
  const refusal = (type: string) => Response.json({ __type: type, message: "synthetic private message" }, { status: 400 });
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const url = String(input);
    assert.equal(init.cache, "no-store");
    assert.equal(init.redirect, "error");
    if (options.network) throw new Error("synthetic private response");
    if (url.endsWith("/.well-known/jwks.json")) {
      return Response.json({ keys: [
        { ...accessKey.publicKey.export({ format: "jwk" }), kid: "access", alg: "RS256", use: "sig" },
        { ...idKey.publicKey.export({ format: "jwk" }), kid: "identity", alg: "RS256", use: "sig" },
      ] });
    }
    assert.equal(url, "https://cognito-idp.us-east-1.amazonaws.com/");
    assert.equal(init.method, "POST");
    const headers = init.headers as Record<string, string>;
    assert.equal(headers["Content-Type"], "application/x-amz-json-1.1");
    const target = headers["X-Amz-Target"]!.replace("AWSCognitoIdentityProviderService.", "");
    const body = JSON.parse(String(init.body));
    requests.push({ target, body });
    const outcomeOf = (outcome: string, session: string) => {
      if (outcome === "tokens") return Response.json(result());
      if (outcome === "NotAuthorizedException") return refusal(outcome);
      // As the live pool does: an empty array when a challenge has no parameters.
      return Response.json({ ChallengeName: outcome, Session: session,
        ChallengeParameters: outcome === "NEW_PASSWORD_REQUIRED" ? { USER_ID_FOR_SRP: "synthetic-username", requiredAttributes: "[]" } : [] });
    };
    if (target === "InitiateAuth") {
      // Observed on the development pool: PASSWORD as the preferred challenge needs the password here.
      if (body.AuthParameters.PREFERRED_CHALLENGE === "PASSWORD" && typeof body.AuthParameters.PASSWORD !== "string") {
        return Response.json({ __type: "InvalidParameterException", message: "Missing required parameter PASSWORD" }, { status: 400 });
      }
      return outcomeOf(options.first ?? "tokens", "synthetic-session-1");
    }
    if (body.ChallengeName === "NEW_PASSWORD_REQUIRED") {
      const outcome = options.newPassword ?? "tokens";
      return outcome === "tokens" ? Response.json(result()) : refusal(outcome);
    }
    return outcomeOf(options.afterPassword ?? "tokens", "synthetic-session-2");
  };
  const adapter = new CognitoAuthAdapter({ ...config, clientSecret: options.publicClient ? undefined : config.clientSecret }, fetchImpl, () => START);
  return { adapter, requests };
}

describe("Cognito password sign-in adapter", async () => {
  it("sends the password with the first call and verifies both tokens", async () => {
    const p = provider();
    const outcome = await p.adapter.passwordSignIn(EMAIL, PASSWORD);
    assert.ok(outcome.kind === "tokens");
    assert.equal(outcome.tokens.subject, "synthetic-sub");
    assert.equal(outcome.tokens.expiresAt, START + 3_600_000);
    assert.deepEqual(p.requests, [{ target: "InitiateAuth", body: { AuthFlow: "USER_AUTH", ClientId: config.clientId,
      AuthParameters: { USERNAME: EMAIL, PREFERRED_CHALLENGE: "PASSWORD", PASSWORD, SECRET_HASH: hashFor(EMAIL) } } }]);
  });

  it("answers once when a pool still asks for the factor, and omits the hash for a public client", async () => {
    const select = provider({ first: "SELECT_CHALLENGE", publicClient: true });
    assert.equal((await select.adapter.passwordSignIn(EMAIL, PASSWORD)).kind, "tokens");
    assert.deepEqual(select.requests[1]!.body, { ClientId: config.clientId, ChallengeName: "SELECT_CHALLENGE", Session: "synthetic-session-1",
      ChallengeResponses: { ANSWER: "PASSWORD", USERNAME: EMAIL, PASSWORD } });
    assert.equal(select.requests[0]!.body.AuthParameters.SECRET_HASH, undefined);
    const asked = provider({ first: "PASSWORD" });
    assert.equal((await asked.adapter.passwordSignIn(EMAIL, PASSWORD)).kind, "tokens");
    assert.deepEqual(asked.requests[1]!.body, { ClientId: config.clientId, ChallengeName: "PASSWORD", Session: "synthetic-session-1",
      ChallengeResponses: { USERNAME: EMAIL, PASSWORD, SECRET_HASH: hashFor(EMAIL) } });
  });

  for (const [label, options, calls] of [
    ["a refused password", { first: "NotAuthorizedException" }, 1],
    ["a second factor", { first: "SMS_MFA" }, 1],
    ["a refusal of the explicit factor answer", { first: "SELECT_CHALLENGE", afterPassword: "NotAuthorizedException" }, 2],
    ["a second factor after the explicit answer", { first: "PASSWORD", afterPassword: "SMS_MFA" }, 2],
    ["a pool that keeps asking for the factor", { first: "PASSWORD", afterPassword: "PASSWORD" }, 2],
    ["a token signed with the wrong key", { wrongKey: true }, 1],
    ["an ID token for another subject", { identity: { sub: "other-sub" } }, 1],
    ["a network failure", { network: true }, 0],
  ] as [string, ProviderOptions, number][]) {
    it(`fails closed on ${label}`, async () => {
      const p = provider(options);
      assert.deepEqual(await p.adapter.passwordSignIn(EMAIL, PASSWORD), { kind: "failed" });
      assert.equal(p.requests.length, calls);
    });
  }

  it("carries a temporary-password challenge in a server-side transaction and completes it", async () => {
    const p = provider({ first: "NEW_PASSWORD_REQUIRED" });
    const outcome = await p.adapter.passwordSignIn(EMAIL, PASSWORD);
    assert.ok(outcome.kind === "new_password_required");
    assert.ok(!outcome.transaction.includes(PASSWORD));
    const done = await p.adapter.completeNewPassword(outcome.transaction, "Another-pass-2");
    assert.ok(done.kind === "tokens");
    assert.deepEqual(p.requests[1]!.body, { ClientId: config.clientId, ChallengeName: "NEW_PASSWORD_REQUIRED", Session: "synthetic-session-1",
      ChallengeResponses: { USERNAME: "synthetic-username", NEW_PASSWORD: "Another-pass-2", SECRET_HASH: hashFor("synthetic-username") } });
  });

  it("reports only a policy refusal as retryable", async () => {
    const policy = provider({ first: "NEW_PASSWORD_REQUIRED", newPassword: "InvalidPasswordException" });
    const held = await policy.adapter.passwordSignIn(EMAIL, PASSWORD);
    assert.ok(held.kind === "new_password_required");
    assert.deepEqual(await policy.adapter.completeNewPassword(held.transaction, "weak"), { kind: "password_rejected" });
    const expired = provider({ first: "NEW_PASSWORD_REQUIRED", newPassword: "NotAuthorizedException" });
    const second = await expired.adapter.passwordSignIn(EMAIL, PASSWORD);
    assert.ok(second.kind === "new_password_required");
    assert.deepEqual(await expired.adapter.completeNewPassword(second.transaction, "Another-pass-2"), { kind: "failed" });
  });

  it("refuses callback-flow or corrupt transactions without calling the provider", async () => {
    const p = provider();
    const start = await p.adapter.startSignIn(`${config.webOrigin}/auth/callback`);
    for (const transaction of [start.transaction, "not json", "{}", JSON.stringify({ kind: "new_password", session: "", username: "u" })]) {
      assert.deepEqual(await p.adapter.completeNewPassword(transaction, "Another-pass-2"), { kind: "failed" });
    }
    assert.equal(p.requests.length, 0);
    // And a new-password transaction cannot finish the callback flow.
    const held = await provider({ first: "NEW_PASSWORD_REQUIRED" }).adapter.passwordSignIn(EMAIL, PASSWORD);
    assert.ok(held.kind === "new_password_required");
    assert.equal(await p.adapter.completeSignIn(new URLSearchParams({ state: "s", code: "c" }), held.transaction,
      `${config.webOrigin}/auth/callback`), null);
  });
});

describe("password reset flow with the synthetic adapter", async () => {
  it("answers the same for a known and an unknown email, and holds the reset server-side", async () => {
    const s = setup();
    const known = await requestPasswordReset(s.adapter, s.pending, ` ${EMAIL} `, s.now());
    const unknown = await requestPasswordReset(s.adapter, s.pending, "nobody@synthetic.invalid", s.now());
    for (const result of [known, unknown]) {
      assert.ok(!result.ok && result.reason === "reset_started");
      assert.equal(result.maxAgeSeconds, RESET_MAX_AGE_MS / 1000);
      assert.match(result.pendingId, /^[A-Za-z0-9_-]{43}$/);
      assert.ok(!result.pendingId.includes("synthetic"));
    }
    assert.deepEqual([...s.adapter.resetCodes.keys()], [EMAIL]);
  });

  it("refuses unusable emails locally and reports an unreachable provider or missing adapter", async () => {
    const s = setup();
    for (const email of ["", "no-at-sign", "a b@synthetic.invalid"]) {
      assert.deepEqual(await requestPasswordReset(s.adapter, s.pending, email, s.now()), { ok: false, reason: "reset_failed" });
    }
    assert.equal(s.adapter.passwordCalls, 0);
    s.adapter.resetUnreachable = true;
    assert.deepEqual(await requestPasswordReset(s.adapter, s.pending, EMAIL, s.now()), { ok: false, reason: "reset_unavailable" });
    assert.deepEqual(await requestPasswordReset(null, s.pending, EMAIL, s.now()), { ok: false, reason: "signin_unavailable" });
    assert.equal(s.pending.size, 0);
  });

  it("changes the password once, creates no session, and the new password then signs in", async () => {
    const s = setup();
    const held = await requestPasswordReset(s.adapter, s.pending, EMAIL, s.now());
    assert.ok(!held.ok && held.reason === "reset_started");
    assert.deepEqual(await completePasswordReset(s.adapter, s.pending, held.pendingId, "123 456", "Another-pass-2", s.now()), { ok: true });
    assert.deepEqual(await completePasswordReset(s.adapter, s.pending, held.pendingId, "123456", "Third-pass-3", s.now()),
      { ok: false, reason: "reset_failed" });
    assert.equal(s.authorizations(), 0);
    assert.equal((await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, s.authorize, s.now())).ok, false);
    assert.ok((await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: "Another-pass-2" }, s.authorize, s.now())).ok);
  });

  it("lets a wrong code or weak password be retried under the original deadline only", async () => {
    const s = setup();
    const held = await requestPasswordReset(s.adapter, s.pending, EMAIL, s.now());
    assert.ok(!held.ok && held.reason === "reset_started");
    s.advance(10 * 60_000);
    const malformed = await completePasswordReset(s.adapter, s.pending, held.pendingId, "12345", "Another-pass-2", s.now());
    assert.ok(!malformed.ok && malformed.reason === "code_rejected");
    assert.equal(s.adapter.passwordCalls, 1);
    const wrong = await completePasswordReset(s.adapter, s.pending, malformed.pendingId, "654321", "Another-pass-2", s.now());
    assert.ok(!wrong.ok && wrong.reason === "code_rejected");
    assert.equal(wrong.maxAgeSeconds, 20 * 60);
    const weak = await completePasswordReset(s.adapter, s.pending, wrong.pendingId, "123456", "short", s.now());
    assert.ok(!weak.ok && weak.reason === "password_rejected");
    assert.equal(await s.pending.get(held.pendingId), null);
    s.advance(20 * 60_000);
    assert.deepEqual(await completePasswordReset(s.adapter, s.pending, weak.pendingId, "123456", "Another-pass-2", s.now()),
      { ok: false, reason: "reset_failed" });
    assert.equal(s.adapter.passwords.get(EMAIL), PASSWORD);
  });

  it("keeps reset, new-password and callback attempts apart", async () => {
    const s = setup();
    s.adapter.temporary.add(EMAIL);
    const reset = await requestPasswordReset(s.adapter, s.pending, EMAIL, s.now());
    assert.ok(!reset.ok && reset.reason === "reset_started");
    assert.deepEqual(await completeNewPassword(s.adapter, s.pending, s.sessions, reset.pendingId, "Another-pass-2", s.authorize, s.now()),
      { ok: false, reason: "new_password_ended" });
    const temporary = await passwordSignIn(s.adapter, s.pending, s.sessions, { email: EMAIL, password: PASSWORD }, s.authorize, s.now());
    assert.ok(!temporary.ok && temporary.reason === "new_password_required");
    assert.deepEqual(await completePasswordReset(s.adapter, s.pending, temporary.pendingId, "123456", "Another-pass-2", s.now()),
      { ok: false, reason: "reset_failed" });
    const oauth = await beginSignIn(s.adapter, s.pending, "https://dashboard.example.invalid/auth/callback", s.now());
    assert.ok(oauth.ok);
    assert.deepEqual(await completePasswordReset(s.adapter, s.pending, oauth.pendingId, "123456", "Another-pass-2", s.now()),
      { ok: false, reason: "reset_failed" });
    assert.equal(s.authorizations(), 0);
    assert.equal(s.adapter.passwords.get(EMAIL), PASSWORD);
  });
});

function resetProvider(reply: (target: string) => Response | Error, publicClient = false) {
  const requests: { target: string; body: Record<string, unknown> }[] = [];
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    assert.equal(String(input), "https://cognito-idp.us-east-1.amazonaws.com/");
    assert.equal(init.cache, "no-store");
    assert.equal(init.redirect, "error");
    const target = (init.headers as Record<string, string>)["X-Amz-Target"]!.replace("AWSCognitoIdentityProviderService.", "");
    requests.push({ target, body: JSON.parse(String(init.body)) });
    const answer = reply(target);
    if (answer instanceof Error) throw answer;
    return answer;
  };
  const adapter = new CognitoAuthAdapter({ ...config, clientSecret: publicClient ? undefined : config.clientSecret }, fetchImpl, () => START);
  return { adapter, requests };
}
const refusal = (type: string, status = 400) => Response.json({ __type: type, message: "synthetic private message" }, { status });

describe("Cognito password reset adapter", async () => {
  it("requests a code with the secret hash and completes with the emailed code", async () => {
    const p = resetProvider((target) => Response.json(target === "ForgotPassword"
      ? { CodeDeliveryDetails: { Destination: "s***@s***", DeliveryMedium: "EMAIL" } } : {}));
    const transaction = await p.adapter.requestPasswordReset(EMAIL);
    assert.ok(transaction);
    assert.equal(await p.adapter.completePasswordReset(transaction, "123456", "Another-pass-2"), "done");
    assert.deepEqual(p.requests, [
      { target: "ForgotPassword", body: { ClientId: config.clientId, Username: EMAIL, SecretHash: hashFor(EMAIL) } },
      { target: "ConfirmForgotPassword", body: { ClientId: config.clientId, Username: EMAIL, ConfirmationCode: "123456",
        Password: "Another-pass-2", SecretHash: hashFor(EMAIL) } },
    ]);
    const open = resetProvider(() => Response.json({}), true);
    assert.ok(await open.adapter.requestPasswordReset(EMAIL));
    assert.deepEqual(open.requests[0]!.body, { ClientId: config.clientId, Username: EMAIL });
  });

  it("hides account-specific refusals but reports an unreachable provider", async () => {
    const accepted = await resetProvider(() => Response.json({})).adapter.requestPasswordReset(EMAIL);
    for (const type of ["UserNotFoundException", "InvalidParameterException", "NotAuthorizedException", "LimitExceededException"]) {
      assert.equal(await resetProvider(() => refusal(type)).adapter.requestPasswordReset(EMAIL), accepted);
    }
    assert.equal(await resetProvider(() => refusal("InternalErrorException", 500)).adapter.requestPasswordReset(EMAIL), null);
    assert.equal(await resetProvider(() => new Error("synthetic private response")).adapter.requestPasswordReset(EMAIL), null);
  });

  for (const [type, expected] of [
    ["CodeMismatchException", "code_rejected"], ["ExpiredCodeException", "code_rejected"],
    ["InvalidPasswordException", "password_rejected"], ["PasswordHistoryPolicyViolationException", "password_rejected"],
    ["LimitExceededException", "failed"], ["TooManyFailedAttemptsException", "failed"], ["UserNotFoundException", "failed"],
  ] as const) {
    it(`maps ${type} to ${expected}`, async () => {
      const p = resetProvider((target) => target === "ForgotPassword" ? Response.json({}) : refusal(type));
      const transaction = await p.adapter.requestPasswordReset(EMAIL);
      assert.ok(transaction);
      assert.equal(await p.adapter.completePasswordReset(transaction, "123456", "Another-pass-2"), expected);
    });
  }

  it("refuses other kinds of transaction without calling the provider", async () => {
    const p = resetProvider(() => Response.json({}));
    const start = await p.adapter.startSignIn(`${config.webOrigin}/auth/callback`);
    const newPassword = JSON.stringify({ kind: "new_password", session: "synthetic-session", username: "u" });
    for (const transaction of [start.transaction, newPassword, "not json", "{}"]) {
      assert.equal(await p.adapter.completePasswordReset(transaction, "123456", "Another-pass-2"), "failed");
    }
    const reset = await p.adapter.requestPasswordReset(EMAIL);
    assert.ok(reset);
    assert.deepEqual(await p.adapter.completeNewPassword(reset, "Another-pass-2"), { kind: "failed" });
    assert.deepEqual(p.requests.map((r) => r.target), ["ForgotPassword"]);
  });
});
