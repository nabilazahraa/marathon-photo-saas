import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { decideAccess } from "../src/lib/access.ts";
import { ApiError, createApiClient } from "../src/lib/api-client.ts";
import { authorizeStaff } from "../src/lib/auth/authorize.ts";
import { beginSignIn, finishSignIn, type PendingSignIn } from "../src/lib/auth/flow.ts";
import { ExpiringStore, SessionStore } from "../src/lib/auth/session-store.ts";
import { acceptOwnInvitation, loadInvitations } from "../src/lib/invitations.ts";
import { canUseDashboard, loadViewer } from "../src/lib/viewer.ts";
import { FakeAuthAdapter } from "./fakes/fake-auth.ts";

const member = "12000000-0000-4000-8000-000000000019";
const organizationId = "10000000-0000-4000-8000-000000000019";
const baseUrl = "http://127.0.0.1:8000";
const invitation = { membershipId: member, organizationId, organizationName: "Synthetic",
  role: "photographer", invitationRevision: 4 };

function fixture(status = 200) {
  let active = false;
  const calls: { path: string; init: RequestInit }[] = [];
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const path = new URL(String(input)).pathname;
    calls.push({ path, init });
    assert.equal(init.cache, "no-store");
    if (path === "/v1/organizer/viewer") return Response.json({ platformAdmin: false, organizations: active
      ? [{ organizationId, organizationName: "Synthetic", role: "photographer" }] : [] });
    if (path === "/v1/staff/invitations") return Response.json({ items: active ? [] : [invitation] });
    assert.equal(path, `/v1/staff/invitations/${member}/accept`);
    assert.equal(init.method, "POST");
    assert.deepEqual(JSON.parse(String(init.body)), { invitationRevision: 4 });
    if (status === 200) active = true;
    return Response.json({}, { status });
  };
  const client = createApiClient({ baseUrl, token: "synthetic", fetchImpl });
  return { client, fetchImpl, calls };
}

function form(id = member, revision = "4") {
  const data = new FormData();
  data.set("membershipId", id);
  data.set("invitationRevision", revision);
  // Untrusted fields must never be forwarded as role or identity authority.
  data.set("role", "owner");
  data.set("email", "synthetic@example.invalid");
  return data;
}

describe("invited-only admission", async () => {
  it("admits a session for own invitations but denies every dashboard capability", async () => {
    const { client, fetchImpl } = fixture();
    assert.equal(await authorizeStaff({ subject: "synthetic-subject", accessToken: "synthetic", expiresAt: Date.now() + 60_000 }, baseUrl, fetchImpl), true);
    const viewer = await loadViewer(client);
    assert.equal(canUseDashboard(viewer), false);
    for (const capability of ["metadata", "upload", "roster", "staff", "billing", "manage"] as const) {
      assert.equal(decideAccess(viewer, organizationId, undefined, capability).ok, false);
    }
    assert.deepEqual(await loadInvitations(client), [invitation]);
  });

  it("keeps callback single use, expiry and local logout for invited-only sessions", async () => {
    let now = 1_800_000_000_000;
    const adapter = new FakeAuthAdapter(() => now);
    const pending = new ExpiringStore<PendingSignIn>(() => now);
    const sessions = new SessionStore(() => now);
    const callback = "http://localhost:3000/auth/callback";
    const start = await beginSignIn(adapter, pending, callback, now);
    assert.ok(start.ok);
    const state = new URL(start.redirectUrl).searchParams.get("state")!;
    const query = new URLSearchParams({ state, code: "ok" });
    const result = await finishSignIn(adapter, pending, sessions, start.pendingId, query, callback,
      (tokens) => authorizeStaff(tokens, baseUrl, fixture().fetchImpl));
    assert.ok(result.ok);
    assert.equal((await finishSignIn(adapter, pending, sessions, start.pendingId, query, callback, async () => true)).ok, false);
    const session = (await sessions.get(result.sessionId))!;
    assert.ok(session);
    now = session.expiresAt;
    assert.equal((await sessions.get(result.sessionId)), null);
    const local = (await sessions.create({ subject: "synthetic-subject", accessToken: "synthetic", expiresAt: now + 60_000 }));
    (await sessions.destroy(local?.id));
    assert.equal((await sessions.get(local?.id)), null);
  });
});

describe("explicit acceptance", async () => {
  it("posts only the selected invitation and revision, then reloads live access", async () => {
    const { client, calls } = fixture();
    assert.equal(await acceptOwnInvitation(client, form()), `/dashboard/o/${organizationId}`);
    assert.equal(canUseDashboard(await loadViewer(client)), true);
    assert.equal(calls.filter((call) => call.init.method === "POST").length, 1);
    assert.deepEqual(await loadInvitations(client), []);
    // P6-014: the viewer is one call; the admin routes are no longer probed.
    assert.ok(calls.every((call) => !call.path.startsWith("/v1/admin/")));
  });
  for (const status of [401, 403, 404, 409, 503]) {
    it(`fails safely on API ${status} and does not reload authorized roles`, async () => {
      const { client, calls } = fixture(status);
      await assert.rejects(acceptOwnInvitation(client, form()), (error) => error instanceof ApiError && error.status === status);
      assert.equal(calls.length, 1);
    });
  }
  it("rejects malformed selectors and revision before calling the API", async () => {
    const { client, calls } = fixture();
    for (const data of [form("../owner"), form(member, "0"), form(member, "1.5"), form(member, "9007199254740992")]) {
      await assert.rejects(acceptOwnInvitation(client, data));
    }
    assert.equal(calls.length, 0);
  });
});
