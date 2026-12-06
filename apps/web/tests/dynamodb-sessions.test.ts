import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { test } from "node:test";
import { DeleteItemCommand, GetItemCommand, PutItemCommand, type AttributeValue } from "@aws-sdk/client-dynamodb";
import { DecryptCommand, GenerateDataKeyCommand } from "@aws-sdk/client-kms";
import { DynamoExpiringStore, SessionStoreUnavailable, sharedSessionConfig, type SessionAwsClients } from "../src/lib/auth/dynamodb-store.ts";
import { SessionStore, digest, type StaffSession } from "../src/lib/auth/session-store.ts";
import { beginSignIn, finishSignIn, type PendingSignIn } from "../src/lib/auth/flow.ts";
import { readCognitoConfig } from "../src/lib/auth/cognito-config.ts";
import { authCookiePolicy } from "../src/lib/auth/cookies.ts";
import { FakeAuthAdapter } from "./fakes/fake-auth.ts";

const config = { table: "marathon-photo-dev-web-auth", keyArn: "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000001" };
const origin = "https://dashboard.example.invalid";
const callback = `${origin}/auth/callback`;

function service() {
  let now = 1_800_000_000_000; let unavailable = false; let decryptions = 0;
  const items = new Map<string, Record<string, AttributeValue>>();
  const keys = new Map<string, { key: Buffer; context: string }>();
  const calls: (GetItemCommand | DeleteItemCommand | PutItemCommand)[] = [];
  const clients = {
    dynamo: { async send(command: GetItemCommand | DeleteItemCommand | PutItemCommand) {
      if (unavailable) throw new Error("synthetic provider details must be hidden");
      calls.push(command);
      if (command instanceof PutItemCommand) {
        assert.equal(command.input.TableName, config.table);
        assert.equal(command.input.ConditionExpression, "attribute_not_exists(pk)");
        const item = structuredClone(command.input.Item!); const pk = item.pk!.S!;
        assert.equal(items.has(pk), false); items.set(pk, item); return {};
      }
      const pk = command.input.Key!.pk!.S!;
      if (command instanceof GetItemCommand) {
        assert.equal(command.input.ConsistentRead, true);
        return { Item: structuredClone(items.get(pk)) };
      }
      // This is one atomic provider operation, with no await between read/delete.
      const old = items.get(pk); items.delete(pk);
      return command.input.ReturnValues === "ALL_OLD" ? { Attributes: structuredClone(old) } : {};
    } },
    kms: { async send(command: GenerateDataKeyCommand | DecryptCommand) {
      if (unavailable) throw new Error("synthetic provider details must be hidden");
      assert.equal(command.input.KeyId, config.keyArn);
      assert.equal(command.input.EncryptionContext?.scope, config.table);
      const context = JSON.stringify(command.input.EncryptionContext);
      if (command instanceof GenerateDataKeyCommand) {
        const wrapped = randomBytes(48); const key = randomBytes(32);
        keys.set(wrapped.toString("hex"), { key, context });
        return { Plaintext: Buffer.from(key), CiphertextBlob: wrapped };
      }
      decryptions++;
      const data = keys.get(Buffer.from(command.input.CiphertextBlob!).toString("hex"));
      if (!data || data.context !== context) throw new Error("invalid context");
      return { Plaintext: Buffer.from(data.key) };
    } },
  } as unknown as SessionAwsClients;
  const instance = () => ({
    sessions: new SessionStore(() => now, new DynamoExpiringStore<StaffSession>(config, "session", clients, () => now)),
    pending: new DynamoExpiringStore<PendingSignIn>(config, "pending", clients, () => now),
  });
  return { instance, items, calls, now: () => now, advance: (ms: number) => { now += ms; },
    unavailable: (value: boolean) => { unavailable = value; }, decryptions: () => decryptions };
}

test("independent SSR instances share encrypted sessions and observe immediate logout", async () => {
  const s = service(); const a = s.instance(); const b = s.instance();
  const tokens = { subject: "synthetic-subject", accessToken: "synthetic-server-only-token", expiresAt: s.now() + 60_000 };
  const created = await a.sessions.create(tokens); assert.ok(created);
  assert.equal((await b.sessions.get(created.id))?.accessToken, tokens.accessToken);
  const pk = `session#${digest(created.id)}`; assert.ok(s.items.has(pk));
  const stored = JSON.stringify([...s.items]);
  assert.equal(stored.includes(created.id), false); assert.equal(stored.includes(tokens.accessToken), false);
  assert.equal(stored.includes(tokens.subject), false);
  await a.sessions.destroy(created.id);
  assert.equal(await b.sessions.get(created.id), null);
  assert.equal(await a.pending.get(created.id), null);
  const calls = s.calls.length;
  assert.equal(await b.sessions.get("malformed"), null); await b.sessions.destroy(undefined);
  assert.equal(s.calls.length, calls);
});

test("concurrent callbacks across SSR instances atomically consume OAuth transactions once", async () => {
  const s = service(); const a = s.instance(); const b = s.instance();
  const adapter = new FakeAuthAdapter(s.now);
  const start = await beginSignIn(adapter, a.pending, callback, s.now()); assert.ok(start.ok);
  const query = new URLSearchParams({ state: new URL(start.redirectUrl).searchParams.get("state")!, code: "ok" });
  const results = await Promise.all([a, b].map(i => finishSignIn(adapter, i.pending, i.sessions,
    start.pendingId, query, callback, async () => true)));
  assert.equal(results.filter(r => r.ok).length, 1);
  assert.equal(await a.pending.take(start.pendingId), null);
  const consumed = s.calls.filter(c => c instanceof DeleteItemCommand && c.input.ReturnValues === "ALL_OLD");
  assert.equal(consumed.length, 3);
  for (const item of s.items.values()) assert.equal(item.pk!.S!.startsWith("pending#"), false);
});

test("expiry is enforced independently of delayed DynamoDB TTL cleanup", async () => {
  const s = service(); const a = s.instance(); const b = s.instance();
  const session = await a.sessions.create({ subject: "synthetic", accessToken: "synthetic", expiresAt: s.now() + 1000 }); assert.ok(session);
  const pending = await a.pending.put({ transaction: "synthetic" }, s.now() + 1000);
  s.advance(1000);
  assert.equal(await b.sessions.get(session.id), null); assert.equal(s.decryptions(), 0);
  assert.equal(s.items.has(`session#${digest(session.id)}`), true);
  assert.equal(await b.pending.take(pending), null); assert.equal(s.items.has(`pending#${digest(pending)}`), false);
});

test("record swapping, altered deadlines and corrupt ciphertext fail closed", async () => {
  for (const tamper of ["expiry", "ciphertext", "namespace"] as const) {
    const s = service(); const a = s.instance();
    const created = await a.sessions.create({ subject: "synthetic", accessToken: "synthetic", expiresAt: s.now() + 1000 }); assert.ok(created);
    const pk = `session#${digest(created.id)}`; const item = s.items.get(pk)!;
    if (tamper === "expiry") item.expiresAt = { N: String(s.now() + 60_000) };
    if (tamper === "ciphertext") item.ciphertext!.B![0]! ^= 1;
    if (tamper === "namespace") { const other = `pending#${digest(created.id)}`; item.pk = { S: other }; s.items.set(other, item); }
    const operation = tamper === "namespace" ? a.pending.take(created.id) : a.sessions.get(created.id);
    await assert.rejects(operation, SessionStoreUnavailable);
  }
});

test("unavailable shared storage never falls back to memory or reports successful sign-in/logout", async () => {
  const s = service(); const a = s.instance(); const adapter = new FakeAuthAdapter(s.now);
  const start = await beginSignIn(adapter, a.pending, callback, s.now()); assert.ok(start.ok);
  const session = await a.sessions.create({ subject: "synthetic", accessToken: "synthetic", expiresAt: s.now() + 60_000 }); assert.ok(session);
  s.unavailable(true);
  assert.deepEqual(await beginSignIn(adapter, a.pending, callback, s.now()), { ok: false, reason: "signin_failed" });
  assert.deepEqual(await finishSignIn(adapter, a.pending, a.sessions, start.pendingId, new URLSearchParams(), callback, async () => { throw new Error("must not authorize"); }), { ok: false, reason: "signin_failed" });
  await assert.rejects(a.sessions.get(session.id), { message: "Authentication session store unavailable" });
  await assert.rejects(a.sessions.destroy(session.id), SessionStoreUnavailable);
});

test("hosted configuration requires exact HTTPS origins and encrypted DynamoDB; localhost remains compatible", () => {
  const env = { MARATHON_ENVIRONMENT: "development", MARATHON_WEB_SESSION_STORE: "dynamodb",
    MARATHON_WEB_SESSION_TABLE: config.table, MARATHON_WEB_SESSION_KEY_ARN: config.keyArn,
    MARATHON_WEB_ORIGIN: origin, MARATHON_API_BASE_URL: "https://api.example.invalid",
    MARATHON_COGNITO_ISSUER: "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Synthetic",
    MARATHON_COGNITO_DOMAIN: "https://synthetic.auth.us-east-1.amazoncognito.com", MARATHON_COGNITO_CLIENT_ID: "synthetic",
    MARATHON_COGNITO_CLIENT_SECRET_ARN: "arn:aws:secretsmanager:us-east-1:000000000000:secret:marathon-photo/dev/cognito-web-client-AbCd12" };
  assert.ok(readCognitoConfig(env));
  assert.deepEqual(sharedSessionConfig(env), config);
  for (const change of [
    { MARATHON_WEB_SESSION_STORE: "memory-local" }, { MARATHON_WEB_SESSION_KEY_ARN: "" },
    { MARATHON_WEB_ORIGIN: "http://dashboard.example.invalid" }, { MARATHON_WEB_ORIGIN: "https://dashboard.example.invalid/path" },
    { MARATHON_API_BASE_URL: "http://localhost:8000" }, { AWS_ENDPOINT_URL: "http://localhost:9000" },
    { MARATHON_COGNITO_CLIENT_SECRET_ARN: undefined }, { MARATHON_COGNITO_CLIENT_SECRET: "synthetic" },
    { MARATHON_COGNITO_CLIENT_SECRET_ARN: env.MARATHON_COGNITO_CLIENT_SECRET_ARN.replace("000000000000", "111111111111") },
    { AWS_ENDPOINT_URL_SECRETS_MANAGER: "https://example.invalid" },
  ]) assert.equal(readCognitoConfig({ ...env, ...change }), null);
  assert.ok(readCognitoConfig({ ...env, MARATHON_COGNITO_CLIENT_SECRET_ARN: undefined, MARATHON_WEB_SESSION_STORE: "memory-local", MARATHON_WEB_ORIGIN: "http://localhost:3000", MARATHON_API_BASE_URL: "http://localhost:8000" }));
  const policy = authCookiePolicy(env);
  assert.equal(policy.sessionName, "__Host-mp_session"); assert.equal(policy.options.secure, true);
  assert.equal(policy.options.httpOnly, true); assert.equal(policy.options.sameSite, "lax");
});
