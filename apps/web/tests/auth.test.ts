import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { getAuthAdapter, installTestAuthAdapter } from "../src/lib/auth/adapter.ts";
import { beginSignIn, finishSignIn, isSafeRedirect, type PendingSignIn } from "../src/lib/auth/flow.ts";
import { ExpiringStore, SESSION_MAX_AGE_MS, SessionStore } from "../src/lib/auth/session-store.ts";
import { FakeAuthAdapter } from "./fakes/fake-auth.ts";

const CALLBACK = "https://dashboard.example.invalid/auth/callback";

function clock(start = 1_800_000_000_000) {
  let now = start;
  return { now: () => now, advance: (ms: number) => (now += ms) };
}

describe("auth adapter registry", async () => {
  it("has no adapter by default, so sign-in is unavailable", async () => {
    assert.equal(getAuthAdapter({ NODE_ENV: "test" }), null);
    const result = await beginSignIn(getAuthAdapter({ NODE_ENV: "test" }), new ExpiringStore(), CALLBACK);
    assert.deepEqual(result, { ok: false, reason: "signin_unavailable" });
  });

  it("refuses injected adapters outside NODE_ENV=test", async () => {
    for (const NODE_ENV of ["production", "development", undefined]) {
      assert.throws(() => installTestAuthAdapter(new FakeAuthAdapter(), { NODE_ENV }), /test-only/);
    }
    assert.equal(getAuthAdapter({ NODE_ENV: "test" }), null);
    installTestAuthAdapter(new FakeAuthAdapter(), { NODE_ENV: "test" });
    assert.equal(getAuthAdapter({ NODE_ENV: "test" })?.name, "fake");
    installTestAuthAdapter(null, { NODE_ENV: "test" });
  });
});

describe("sign-in flow with the synthetic adapter", async () => {
  async function start() {
    const c = clock();
    const adapter = new FakeAuthAdapter(c.now);
    const pending = new ExpiringStore<PendingSignIn>(c.now);
    const sessions = new SessionStore(c.now);
    const begun = await beginSignIn(adapter, pending, CALLBACK, c.now());
    assert.ok(begun.ok);
    const state = new URL(begun.redirectUrl).searchParams.get("state") ?? "";
    return { c, adapter, pending, sessions, begun, state };
  }

  it("creates a server-side session; the cookie value is not the token", async () => {
    const { adapter, pending, sessions, begun, state } = await start();
    const done = await finishSignIn(adapter, pending, sessions, begun.pendingId,
      new URLSearchParams({ state, code: "ok" }), CALLBACK, async () => true);
    assert.ok(done.ok);
    assert.match(done.sessionId, /^[A-Za-z0-9_-]{43}$/);
    const token = adapter.issued.get(state)?.accessToken ?? "";
    assert.ok(token);
    assert.ok(!done.sessionId.includes(token));
    assert.equal((await sessions.get(done.sessionId))?.accessToken, token);
  });

  it("is single use: a replayed callback fails", async () => {
    const { adapter, pending, sessions, begun, state } = await start();
    const query = new URLSearchParams({ state, code: "ok" });
    assert.ok((await finishSignIn(adapter, pending, sessions, begun.pendingId, query, CALLBACK, async () => true)).ok);
    const replay = await finishSignIn(adapter, pending, sessions, begun.pendingId, query, CALLBACK, async () => true);
    assert.deepEqual(replay, { ok: false, reason: "signin_failed" });
  });

  it("rejects a mismatched state and consumes the attempt", async () => {
    const { adapter, pending, sessions, begun, state } = await start();
    const bad = await finishSignIn(adapter, pending, sessions, begun.pendingId,
      new URLSearchParams({ state: "forged", code: "ok" }), CALLBACK, async () => true);
    assert.equal(bad.ok, false);
    const retry = await finishSignIn(adapter, pending, sessions, begun.pendingId,
      new URLSearchParams({ state, code: "ok" }), CALLBACK, async () => true);
    assert.equal(retry.ok, false);
  });

  it("rejects a missing or unknown pending cookie", async () => {
    const { adapter, pending, sessions, state } = await start();
    const query = new URLSearchParams({ state, code: "ok" });
    for (const id of [undefined, "", "x".repeat(43), "../../etc"]) {
      assert.equal((await finishSignIn(adapter, pending, sessions, id, query, CALLBACK, async () => true)).ok, false);
    }
  });

  it("expires a pending attempt after ten minutes", async () => {
    const { c, adapter, pending, sessions, begun, state } = await start();
    c.advance(10 * 60 * 1000);
    const late = await finishSignIn(adapter, pending, sessions, begun.pendingId,
      new URLSearchParams({ state, code: "ok" }), CALLBACK, async () => true);
    assert.equal(late.ok, false);
  });

  it("maps adapter errors and unsafe redirects to signin_failed", async () => {
    const adapter = new FakeAuthAdapter();
    adapter.failNextStart = true;
    assert.deepEqual(await beginSignIn(adapter, new ExpiringStore(), CALLBACK),
      { ok: false, reason: "signin_failed" });
    const unsafe = new FakeAuthAdapter();
    unsafe.redirectBase = "javascript:alert(1)";
    assert.equal((await beginSignIn(unsafe, new ExpiringStore(), CALLBACK)).ok, false);
  });
});

describe("session store", async () => {
  it("caps sessions at the token expiry and eight hours", async () => {
    const c = clock();
    const store = new SessionStore(c.now);
    const short = (await store.create({ subject: "synthetic-subject", accessToken: "t", expiresAt: c.now() + 60_000 }));
    assert.equal(short?.maxAgeSeconds, 60);
    const long = (await store.create({ subject: "synthetic-subject", accessToken: "t", expiresAt: c.now() + 48 * 3_600_000 }));
    assert.equal(long?.maxAgeSeconds, SESSION_MAX_AGE_MS / 1000);
    c.advance(60_000);
    assert.equal((await store.get(short?.id)), null);
    assert.ok((await store.get(long?.id)));
  });

  it("refuses expired or empty tokens and supports destroy", async () => {
    const c = clock();
    const store = new SessionStore(c.now);
    assert.equal((await store.create({ subject: "synthetic-subject", accessToken: "", expiresAt: c.now() + 1000 })), null);
    assert.equal((await store.create({ subject: "", accessToken: "t", expiresAt: c.now() + 1000 })), null);
    assert.equal((await store.create({ subject: "synthetic-subject", accessToken: "t", expiresAt: c.now() })), null);
    for (const expiresAt of [NaN, Infinity, -Infinity, c.now() + 999]) {
      assert.equal((await store.create({ subject: "synthetic-subject", accessToken: "t", expiresAt })), null);
    }
    const s = (await store.create({ subject: "synthetic-subject", accessToken: "t", expiresAt: c.now() + 1000 }));
    (await store.destroy(s?.id));
    assert.equal((await store.get(s?.id)), null);
  });

  it("allows only absolute https redirects, or http on loopback", async () => {
    assert.ok(isSafeRedirect("https://idp.example.invalid/a"));
    assert.ok(isSafeRedirect("http://localhost:9000/a"));
    for (const bad of ["/relative", "http://idp.example.invalid", "https://u:p@idp.example.invalid", "data:text/html,x"]) {
      assert.equal(isSafeRedirect(bad), false, bad);
    }
  });
});
