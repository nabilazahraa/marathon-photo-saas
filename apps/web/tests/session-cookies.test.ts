import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { describe, it } from "node:test";
import { PENDING_MAX_AGE_MS, SESSION_MAX_AGE_MS, SessionStore } from "../src/lib/auth/session-store.ts";

// Next resolves its extensionless entry points in the bundler. Resolve that single
// entry point for Node's native test runner, without replacing any implementation.
const hooks = registerHooks({
  resolve(specifier, context, nextResolve) {
    return nextResolve(specifier === "next/headers" ? "next/headers.js" : specifier, context);
  },
});
process.env.MARATHON_ENVIRONMENT = "development";
process.env.MARATHON_WEB_ORIGIN = "http://localhost:3000";
const { cookieOptions, SESSION_COOKIE } = await import("../src/server/session.ts");
const { NextResponse } = await import("next/server.js");
hooks.deregister();

describe("session cookies and server expiry", async () => {
  it("retains the ten-minute pending and eight-hour session limits", async () => {
    assert.equal(PENDING_MAX_AGE_MS, 10 * 60 * 1000);
    assert.equal(SESSION_MAX_AGE_MS, 8 * 60 * 60 * 1000);
  });
  for (const [label, lifetime, expectedSeconds] of [
    ["access-token deadline", 60_000, 60],
    ["fractional second rounded down", 60_999, 60],
    ["eight-hour absolute cap", 48 * 3_600_000, SESSION_MAX_AGE_MS / 1000],
  ] as const) {
    it(`uses the ${label} without relying on cookie expiry for authorization`, async (t) => {
      const start = 1_800_000_000_000;
      t.mock.timers.enable({ apis: ["Date"], now: start });
      const sessions = new SessionStore();
      const session = (await sessions.create({ subject: "synthetic-subject", accessToken: "synthetic", expiresAt: start + lifetime }));
      assert.ok(session);
      assert.equal(session.maxAgeSeconds, expectedSeconds);
      const response = new NextResponse();
      response.cookies.set(SESSION_COOKIE, session.id, cookieOptions(session.maxAgeSeconds));
      const cookie = response.cookies.get(SESSION_COOKIE);
      assert.equal(cookie?.maxAge, expectedSeconds);
      assert.equal(cookie?.httpOnly, true);
      assert.equal(cookie?.sameSite, "lax");
      assert.equal(cookie?.secure, false);
      assert.equal(cookie?.path, "/");
      const expires = cookie?.expires;
      assert.ok(expires instanceof Date);
      assert.equal(expires.getTime(), start + expectedSeconds * 1000);
      const effectiveLifetime = Math.min(lifetime, SESSION_MAX_AGE_MS);
      t.mock.timers.tick(effectiveLifetime - 1);
      assert.ok((await sessions.get(session.id)));
      t.mock.timers.tick(1);
      // Even a client that replays its captured cookie at/after expiry is rejected.
      assert.equal((await sessions.get(session.id)), null);
      t.mock.timers.tick(1);
      assert.equal((await sessions.get(session.id)), null);
    });
  }

  it("expires the cookie with the same options and revokes the captured server session", async (t) => {
    t.mock.timers.enable({ apis: ["Date"], now: 1_800_000_000_000 });
    const sessions = new SessionStore();
    const session = (await sessions.create({ subject: "synthetic-subject", accessToken: "synthetic", expiresAt: Date.now() + 60_000 }));
    assert.ok(session && (await sessions.get(session.id)));
    // These are the exact store operation/options used by signOut and /auth/expired.
    (await sessions.destroy(session.id));
    (await sessions.destroy(session.id));
    const response = new NextResponse();
    response.cookies.set(SESSION_COOKIE, "", cookieOptions(0));
    assert.equal(response.cookies.get(SESSION_COOKIE)?.maxAge, 0);
    assert.equal(response.cookies.get(SESSION_COOKIE)?.httpOnly, true);
    assert.match(response.headers.get("set-cookie") ?? "", /Max-Age=0/);
    assert.equal((await sessions.get(session.id)), null);
  });
});
