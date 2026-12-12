import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { createApiClient } from "../src/lib/api-client.ts";
import { SessionStore } from "../src/lib/auth/session-store.ts";
import { handleUploadControl, parseUploadCommand } from "../src/server/upload-control.ts";
import { MAX_FILE_BYTES, PART_BYTES, type UploadCommand } from "../src/lib/upload-contract.ts";

const orgId = "10000000-0000-4000-8000-000000000001";
const eventId = "20000000-0000-4000-8000-000000000001";
const batchId = "30000000-0000-4000-8000-000000000001";
const uploadId = "40000000-0000-4000-8000-000000000001";
const origin = "https://dashboard.example.invalid";
const etag = '"0123456789abcdef0123456789abcdef"';
const CHECKSUM = "n4bQgYhMfWWaL+qgxVrQFaO/TxsrC4Is0V1sFbDwCgg=";
const session = { id: uploadId, uploadBatchId: batchId, status: "uploading", expiresAt: "2026-11-22T00:00:00Z", completedAt: null, partSizeBytes: PART_BYTES, maxFileSizeBytes: MAX_FILE_BYTES, validationStatus: null, validationErrorCode: null };
const batch = { id: batchId, eventId, status: "uploading", originalCount: 0, sessions: [session] };
const commands: UploadCommand[] = [{ operation: "window" }, { operation: "createBatch", batchId }, { operation: "batch", batchId }, { operation: "completeBatch", batchId }, { operation: "createSession", batchId, uploadId, sourceFilename: "synthetic.jpg" }, { operation: "session", uploadId }, { operation: "signPart", uploadId, partNumber: 1, contentLength: 9, checksumSha256: CHECKSUM }, { operation: "completeUpload", uploadId, parts: [{ partNumber: 1, etag, checksumSha256: CHECKSUM }] }, { operation: "abortUpload", uploadId }];
function setup(options: { role?: string; memberOrg?: string; returnedOrg?: string; returnedEvent?: string; error?: number; eventError?: number; extra?: object; session?: boolean; windowOpen?: boolean } = {}) {
  const calls: { path: string; method: string; body: unknown }[] = [];
  const client = createApiClient({ baseUrl: "https://api.example.invalid", token: "synthetic-server-held-token", fetchImpl: async (url, init) => {
    assert.equal(new Headers(init.headers).get("authorization"), "Bearer synthetic-server-held-token");
    assert.equal(init.cache, "no-store"); assert.equal(init.redirect, "error");
    const path = new URL(url).pathname; calls.push({ path, method: init.method ?? "GET", body: init.body ? JSON.parse(String(init.body)) : undefined });
    const json = (value: unknown, status = 200) => Response.json(value, { status });
    if (path === "/v1/organizer/organizations") return json({ items: [{ organizationId: options.memberOrg ?? orgId, role: options.role ?? "photographer" }] });
    if (path === `/v1/organizer/events/${eventId}`) return options.eventError ? json({ detail: "private diagnostics" }, options.eventError) : json({ id: options.returnedEvent ?? eventId, organizationId: options.returnedOrg ?? orgId, status: "published" });
    if (options.error) return json({ code: "internal_provider_error", detail: "private diagnostics", token: "synthetic-server-held-token" }, options.error);
    if (path.endsWith("upload-window")) return json({ eventId, isOpen: options.windowOpen ?? true, ...options.extra });
    if (path.endsWith("/parts")) return json({ partNumber: 1, url: "https://storage.example.invalid/synthetic?temporary=capability", expiresIn: 900, ...options.extra });
    if (path.includes("/uploads/") || path.endsWith("/sessions")) return json({ ...session, ...options.extra });
    return json({ ...batch, ...options.extra });
  } });
  const request = (body: unknown, headers?: Record<string, string>, method = "POST") => new Request(`${origin}/dashboard/o/${orgId}/events/${eventId}/upload/control`, { method, headers: { origin, "content-type": "application/json", ...headers }, ...(method === "POST" ? { body: JSON.stringify(body) } : {}) });
  const run = (body: unknown, headers?: Record<string, string>) => handleUploadControl(request(body, headers), { orgId, eventId }, { origin, client: async () => options.session === false ? null : client });
  return { run, calls, request, client };
}

describe("upload control: scope, CSRF and privacy", async () => {
  it("requires an existing session before any FastAPI call", async () => {
    const h = setup({ session: false }); const r = await h.run(commands[0]);
    assert.equal(r.status, 401); assert.equal(h.calls.length, 0); assert.equal(r.headers.get("cache-control"), "no-store, private"); assert.equal(r.headers.has("location"), false);
  });
  it("rejects an expired opaque staff session", async () => {
    let now = 1000; const sessions = new SessionStore(() => now);
    const cookie = (await sessions.create({ subject: "synthetic-subject", accessToken: "synthetic", expiresAt: 3000 }))!; now = 4000;
    const h = setup(); const r = await handleUploadControl(h.request(commands[0]), { orgId, eventId }, { origin, client: async () => (await sessions.get(cookie.id)) ? h.client : null });
    assert.equal(r.status, 401); assert.equal(h.calls.length, 0);
  });
  for (const role of ["billing", "viewer", "manager", "editor"]) it(`denies ${role} membership before event or upload requests`, async () => {
    const h = setup({ role }); assert.equal((await h.run(commands[0])).status, 403); assert.equal(h.calls.length, 1);
  });
  for (const role of ["owner", "admin"]) it(`forwards ${role} membership to the API, which decides (P4-009)`, async () => {
    const h = setup({ role }); assert.equal((await h.run(commands[0])).status, 200); assert.equal(h.calls.length, 3);
  });
  it("rejects another organization selected by the browser", async () => {
    const h = setup({ memberOrg: batchId }); assert.equal((await h.run(commands[0])).status, 403); assert.equal(h.calls.length, 1);
  });
  for (const fields of [{ returnedOrg: batchId }, { returnedEvent: batchId }]) it(`binds the event to its resolved organization: ${JSON.stringify(fields)}`, async () => {
    const h = setup(fields); assert.equal((await h.run(commands[0])).status, 404); assert.equal(h.calls.length, 2);
  });
  for (const description of ["missing assignment", "revoked assignment", "wrong event"]) it(`preserves authoritative denial for ${description}`, async () => {
    const h = setup({ eventError: 404 }); assert.equal((await h.run(commands[0])).status, 404); assert.equal(h.calls.length, 2);
  });
  for (const assignment of ["manager", "editor", "revoked photographer"]) it(`cannot bypass the upload API's ${assignment} assignment denial`, async () => {
    const h = setup({ error: 403 }); assert.equal((await h.run(commands[1])).status, 403);
  });
  for (const status of [401, 403, 404, 409, 503]) it(`sanitizes upstream ${status}, including foreign batches and closed windows`, async () => {
    const h = setup({ error: status }); const r = await h.run({ operation: "batch", batchId });
    assert.equal(r.status, status); const body = await r.text(); assert.doesNotMatch(body, /diagnostics|provider|token|https:/); assert.equal(r.headers.has("location"), false);
  });
  for (const headers of [{ origin: "https://attacker.example.invalid" }, { origin: "null" }, { origin: "" }, { "sec-fetch-site": "cross-site" }, { "content-type": "multipart/form-data" }] as Record<string, string>[]) it(`rejects unsafe origin/content type ${JSON.stringify(headers)}`, async () => {
    const h = setup(); assert.ok([403, 415].includes((await h.run(commands[0], headers)).status)); assert.equal(h.calls.length, 0);
  });
  it("does not trust request Host or forwarded origin", async () => {
    const h = setup(); const request = new Request("https://attacker.example.invalid/control", { method: "POST", headers: { origin, "content-type": "application/json", "x-forwarded-host": "dashboard.example.invalid" }, body: JSON.stringify(commands[0]) });
    assert.equal((await handleUploadControl(request, { orgId, eventId }, { origin, client: async () => h.client })).status, 403); assert.equal(h.calls.length, 0);
  });
  for (const id of ["../admin", "https://evil.example.invalid/", `${eventId}/uploads`, "%2e%2e", "bad"]) it(`rejects malicious scope ${id}`, async () => {
    const h = setup(); assert.equal((await handleUploadControl(h.request(commands[0]), { orgId, eventId: id }, { origin, client: async () => h.client })).status, 422); assert.equal(h.calls.length, 0);
  });
  it("fails closed without configured origin and rejects non-POST methods", async () => {
    const h = setup(); assert.equal((await handleUploadControl(h.request(commands[0]), { orgId, eventId }, { origin: null, client: async () => h.client })).status, 403);
    assert.equal((await handleUploadControl(h.request({}, {}, "GET"), { orgId, eventId }, { origin, client: async () => h.client })).status, 405);
  });
  it("bounds actual JSON bytes and rejects image/raw and malformed bodies", async () => {
    const h = setup(); assert.equal((await h.run({ operation: "window", bytes: "x".repeat(5000) })).status, 413);
    const malformed = new Request(`${origin}/control`, { method: "POST", headers: { origin, "content-type": "application/json" }, body: "{" });
    assert.equal((await handleUploadControl(malformed, { orgId, eventId }, { origin, client: async () => h.client })).status, 422); assert.equal(h.calls.length, 0);
  });
  it("projects successful payloads; never returns token, private key, handles or photo identifiers", async () => {
    const h = setup({ extra: { accessToken: "synthetic-server-held-token", objectKey: "private-original-key", providerHandle: "private-handle", photoId: uploadId } });
    for (const c of commands) {
      const r = await h.run(c); assert.equal(r.status, 200); const body = await r.text();
      assert.doesNotMatch(body, /synthetic-server-held-token|private-original-key|private-handle|accessToken|objectKey|providerHandle|photoId/);
      assert.equal(r.headers.get("cache-control"), "no-store, private");
    }
  });
});

describe("upload control: exact v0.14 contracts", async () => {
  it("uses only the supported paths and precise request bodies", async () => {
    const h = setup(); for (const command of commands) assert.equal((await h.run(command)).status, 200);
    const paths = h.calls.filter(c => !c.path.endsWith(eventId) && !c.path.endsWith("organizations"));
    const base = `/v1/organizer/events/${eventId}`;
    assert.deepEqual(paths, [
      { path: `${base}/upload-window`, method: "GET", body: undefined },
      { path: `${base}/upload-batches`, method: "POST", body: { batchId } },
      { path: `${base}/upload-batches/${batchId}`, method: "GET", body: undefined },
      { path: `${base}/upload-batches/${batchId}/complete`, method: "POST", body: undefined },
      { path: `${base}/upload-batches/${batchId}/sessions`, method: "POST", body: { uploadId, sourceFilename: "synthetic.jpg" } },
      { path: `${base}/uploads/${uploadId}`, method: "GET", body: undefined },
      { path: `${base}/uploads/${uploadId}/parts`, method: "POST", body: { partNumber: 1, contentLength: 9, checksumSha256: CHECKSUM } },
      { path: `${base}/uploads/${uploadId}/complete`, method: "POST", body: { parts: [{ partNumber: 1, etag, checksumSha256: CHECKSUM }] } },
      { path: `${base}/uploads/${uploadId}/abort`, method: "POST", body: undefined },
    ]);
  });
  for (const isOpen of [true, false]) it(`published event uses upload-window isOpen=${isOpen}, without an ingesting check`, async () => {
    const h = setup({ windowOpen: isOpen }); assert.deepEqual(await (await h.run(commands[0])).json(), { eventId, isOpen });
  });
  const invalid = [null, {}, { operation: "pipeline-progress" }, { operation: "PUT", path: "/upload-window", isOpen: true }, { operation: "window", url: "https://evil.example.invalid" }, { operation: "createBatch", batchId: eventId.replace("4000", "1000") }, { operation: "batch", batchId: "../x" }, { operation: "createSession", batchId, uploadId, sourceFilename: "../x.jpg" }, { operation: "createSession", batchId, uploadId, sourceFilename: "bad\n.jpg" }, { operation: "createSession", batchId, uploadId, sourceFilename: "x".repeat(256) }, { operation: "signPart", uploadId, partNumber: 6 }, { operation: "signPart", uploadId, partNumber: "1" }, { operation: "completeUpload", uploadId, parts: [] }, { operation: "completeUpload", uploadId, parts: [{ partNumber: 2, etag }, { partNumber: 1, etag }] }, { operation: "completeUpload", uploadId, parts: [{ partNumber: 1, etag }, { partNumber: 1, etag }] }, { operation: "completeUpload", uploadId, parts: [{ partNumber: 1, etag: "guessed" }] }, { operation: "completeUpload", uploadId, parts: [{ partNumber: 1, etag, objectKey: "forbidden" }] }];
  for (const [index, value] of invalid.entries()) it(`rejects unsupported or malformed command ${index + 1}`, () => assert.throws(() => parseUploadCommand(value)));
  // P3-024: the signed length and SHA-256 must be exact, canonical and present at both steps.
  const sign = { operation: "signPart", uploadId, partNumber: 1, contentLength: 9, checksumSha256: CHECKSUM };
  const integrity = [{ contentLength: 0 }, { contentLength: PART_BYTES + 1 }, { contentLength: 1.5 }, { contentLength: "9" }, { contentLength: undefined },
    { checksumSha256: "a".repeat(64) }, { checksumSha256: CHECKSUM.slice(0, -1) }, { checksumSha256: CHECKSUM.replace("g=", "h=") }, { checksumSha256: undefined }]
    .map(change => ({ ...sign, ...change }));
  integrity.push({ operation: "completeUpload", uploadId, parts: [{ partNumber: 1, etag }] } as never);
  integrity.push({ operation: "completeUpload", uploadId, parts: [{ partNumber: 1, etag, checksumSha256: "x" }] } as never);
  for (const [index, value] of integrity.entries()) it(`rejects part-integrity violation ${index + 1}`, () => assert.throws(() => parseUploadCommand(value)));
  for (const url of ["http://storage.example.invalid/x", "https://user:pass@storage.example.invalid/x", "https://storage.example.invalid/x#fragment"]) it(`rejects unsafe signing response ${url}`, async () => {
    const h = setup({ extra: { url } }); assert.equal((await h.run({ operation: "signPart", uploadId, partNumber: 1, contentLength: 9, checksumSha256: CHECKSUM })).status, 422);
  });
});
