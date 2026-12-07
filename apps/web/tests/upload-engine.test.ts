import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { MAX_FILE_BYTES, PART_BYTES, ETAG, fileProblem, partRanges, UploadFailure, validationMessage, VALIDATION_CODES } from "../src/lib/upload-contract.ts";
import { UploadEngine, sessionState } from "../src/lib/upload-engine.ts";
import { fingerprint, UploadPlanStore } from "../src/lib/upload-storage.ts";
import { harness, syntheticFile, ETAG_VALUE, ORG, OWNER, EVENT, MemoryPlanStorage, until } from "./fakes/fake-upload.ts";

describe("JPEG selection and batch capacity", () => {
  it("rejects empty, unsupported, oversized and unsafe filenames; accepts exactly 50 MiB", () => {
    for (const file of [{ name: "x.jpg", type: "image/jpeg", size: 0 }, { name: "x.png", type: "image/png", size: 1 }, { name: "x.jpg", type: "image/png", size: 1 }, { name: "x.jpg", type: "image/jpeg", size: MAX_FILE_BYTES + 1 }, { name: "../x.jpg", type: "image/jpeg", size: 1 }]) assert.ok(fileProblem(file));
    assert.equal(fileProblem({ name: "x.JPG", type: "image/jpeg", size: MAX_FILE_BYTES }), null);
    assert.equal(fileProblem({ name: "x.jpeg", type: "", size: 1 }), null);
    // MPO originals (P4-007): accepted by name with the types browsers report for them.
    for (const type of ["", "image/mpo", "image/jpeg"]) assert.equal(fileProblem({ name: "Camera.MPO", type, size: 1 }), null);
    assert.ok(fileProblem({ name: "x.mpo", type: "image/png", size: 1 }));
    assert.ok(fileProblem({ name: "x.mpo.png", type: "", size: 1 }));
  });
  it("reports individual invalid selections without creating server sessions", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile(0), syntheticFile(1, "bad.png")]);
    assert.equal(h.engine.rows.size, 0); assert.equal(h.engine.selectionIssues.length, 2); assert.equal(h.commands.length, 0);
  });
  it("deduplicates repeated local selections and rejects changed bytes with identical metadata", async () => {
    const h = harness(); await h.engine.restore();
    await h.engine.select([syntheticFile(), syntheticFile()]); const id = [...h.engine.rows.keys()][0];
    await h.engine.select([syntheticFile()]); assert.equal(h.engine.rows.size, 1); assert.equal([...h.engine.rows.keys()][0], id);
    await h.engine.select([syntheticFile(10, "synthetic.jpg", 8)]);
    assert.match(h.engine.message, /does not match/); assert.equal(h.engine.rows.size, 1); assert.equal(h.engine.selectionIssues.length, 1);
  });
  it("supports exactly 2,000 files using one manifest update; rejects selections over 2,000", async () => {
    const h = harness(); await h.engine.restore();
    await h.engine.select(Array.from({ length: 2000 }, (_, i) => syntheticFile(1, `synthetic-${i}.jpg`)));
    assert.equal(h.engine.rows.size, 2000); assert.equal(h.engine.capacityUsed, 2000); assert.equal(h.storage.writes, 2001); assert.equal(h.commands.length, 0);
    await h.engine.select([syntheticFile(1, "extra.jpg")]); assert.equal(h.engine.rows.size, 2000);
    const fresh = harness(); await fresh.engine.restore(); await fresh.engine.select(Array.from({ length: 2001 }, (_, i) => syntheticFile(1, `synthetic-${i}.jpg`)));
    assert.equal(fresh.engine.rows.size, 0); assert.match(fresh.engine.message, /2,000/);
  });
  it("counts existing aborted and expired remote sessions against capacity", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const b = h.engine.batch!;
    for (let i = 0; i < 1999; i++) h.sessions.set(crypto.randomUUID(), { ...b.sessions[0]!, id: crypto.randomUUID(), status: i % 2 ? "aborted" : "expired" });
    await h.engine.refresh(); assert.equal(h.engine.capacityUsed, 2000);
    await h.engine.select([syntheticFile(1, "extra.jpg")]); assert.equal(h.engine.rows.size, 1); assert.match(h.engine.message, /cannot accept/);
  });
});

describe("multipart slicing, progress and response recovery", () => {
  for (const size of [1, PART_BYTES, PART_BYTES + 1, MAX_FILE_BYTES]) it(`slices ${size} bytes with ordered parts and real ETags`, async () => {
    const h = harness(); await h.engine.restore(); const file = syntheticFile(size); await h.engine.select([file]);
    await h.engine.start(); const row = [...h.engine.rows.values()][0]!;
    assert.equal(row.state, "awaiting"); assert.equal(row.loaded, size); assert.equal(h.engine.batch?.originalCount, 0);
    const ranges = partRanges(size); assert.deepEqual(h.puts.map(p => p.blob.size), ranges.map(p => p.end - p.start));
    for (const p of h.puts) assert.equal(new Uint8Array(await p.blob.arrayBuffer())[0], 7);
    const complete = h.commands.find(c => c.operation === "completeUpload");
    // P3-024: each signed part and completion carries the exact slice length and SHA-256.
    const digests = await Promise.all(ranges.map(async r => Buffer.from(await crypto.subtle.digest("SHA-256", await file.slice(r.start, r.end).arrayBuffer())).toString("base64")));
    assert.deepEqual(complete, { operation: "completeUpload", uploadId: row.plan.id, parts: ranges.map((r, i) => ({ partNumber: r.partNumber, etag: ETAG_VALUE, checksumSha256: digests[i] })) });
    assert.deepEqual(h.commands.filter(c => c.operation === "signPart").map(c => c.operation === "signPart" && [c.partNumber, c.contentLength, c.checksumSha256]), ranges.map((r, i) => [r.partNumber, r.end - r.start, digests[i]]));
    assert.deepEqual(h.puts.map(p => p.checksumSha256), digests);
  });
  it("shows byte progress only when the storage transport reports it", async () => {
    let release!: () => void;
    const h = harness({ put: async (_url, blob, _signal, progress) => { progress(3); await new Promise<void>(r => { release = r; }); progress(blob.size); return ETAG_VALUE; } });
    await h.engine.restore(); await h.engine.select([syntheticFile(10)]); const job = h.engine.start();
    await until(() => !!release); const row = [...h.engine.rows.values()][0]!;
    assert.equal(row.loaded, 3); assert.equal(row.plan.parts.length, 0); assert.equal(h.commands.some(c => c.operation === "completeUpload"), false);
    release(); await job; assert.equal(row.loaded, 10);
  });
  for (const failure of ["network interruption", "lost PUT response", "expired URL", "missing ETag"]) it(`recovers ${failure} with a fresh URL and the same session/part`, async () => {
    let attempts = 0;
    const h = harness({ put: async () => { attempts++; if (attempts === 1) throw new UploadFailure(failure === "missing ETag" ? "etag" : "storage"); return ETAG_VALUE; } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const row = [...h.engine.rows.values()][0]!; const batchId = h.engine.plan.batchId; const uploadId = row.plan.id;
    assert.equal(row.state, "retryable"); assert.equal(row.plan.parts.length, 0); assert.equal(h.commands.some(c => c.operation === "completeUpload"), false);
    await h.engine.start(); assert.equal(row.state, "awaiting"); assert.equal(h.engine.plan.batchId, batchId); assert.equal(row.plan.id, uploadId); assert.equal(h.sessions.size, 1);
    assert.equal(h.commands.filter(c => c.operation === "signPart").length, 2);
  });
  it("does not guess an invalid ETag or complete prematurely", async () => {
    const h = harness({ put: async () => "wrong" }); await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    assert.equal(h.commands.some(c => c.operation === "completeUpload"), false); assert.equal([...h.engine.rows.values()][0]!.plan.parts.length, 0);
    assert.equal(ETAG.test(ETAG_VALUE), true); assert.equal(ETAG.test("a".repeat(32)), true); assert.equal(ETAG.test("a".repeat(64)), false);
  });
  it("retries completion with all checkpointed ETags and no repeated PUT", async () => {
    let failure = true;
    const h = harness({ intercept: c => { if (c.operation === "completeUpload" && failure) { failure = false; throw new UploadFailure("unavailable"); } } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); assert.equal(h.puts.length, 1);
    await h.engine.start(); assert.equal(h.puts.length, 1); assert.equal(h.commands.filter(c => c.operation === "completeUpload").length, 2);
    assert.equal([...h.engine.rows.values()][0]!.state, "awaiting");
  });
  it("reconciles a server-completed session after a lost completion response", async () => {
    let completed = false;
    const h = harness({ intercept: c => {
      if (c.operation === "completeUpload" && !completed) { completed = true; const s = h.sessions.get(c.uploadId)!; s.status = "completed"; s.validationStatus = "accepted"; throw new UploadFailure("unavailable"); }
    } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    assert.equal([...h.engine.rows.values()][0]!.state, "accepted"); assert.equal(h.puts.length, 1); assert.equal(h.sessions.size, 1);
  });
  it("reuses the original UUID after session creation loses its response", async () => {
    let attempts = 0;
    const h = harness({ intercept: c => { if (c.operation === "createSession" && attempts++ === 0) throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const id = [...h.engine.rows.keys()][0]!;
    await h.engine.start(); await h.engine.start();
    assert.equal(h.sessions.size, 1); assert.ok(h.commands.filter(c => c.operation === "createSession").every(c => c.uploadId === id));
  });
});

describe("safe pause, cancellation and recovery metadata", () => {
  it("pauses an active PUT without aborting its multipart session, then resumes", async () => {
    let first = true;
    const h = harness({ put: async (_url, _blob, signal) => {
      if (first) { first = false; await new Promise<void>((_resolve, reject) => signal.addEventListener("abort", () => reject(new DOMException("Paused", "AbortError")), { once: true })); }
      return ETAG_VALUE;
    } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const job = h.engine.start(); await until(() => h.puts.length === 1);
    const row = [...h.engine.rows.values()][0]!; h.engine.pause(row.plan.id); await job;
    assert.equal(row.state, "paused"); assert.equal(h.commands.some(c => c.operation === "abortUpload"), false);
    await h.engine.start(); assert.equal(row.state, "awaiting"); assert.equal(h.sessions.size, 1);
  });
  it("persists a partially successful file, verifies reselected bytes, and uploads only its missing part", async () => {
    let attempts = 0;
    const h = harness({ put: async () => { if (++attempts === 2) throw new UploadFailure("storage"); return ETAG_VALUE; } });
    const file = syntheticFile(PART_BYTES + 3); await h.engine.restore(); await h.engine.select([file]); await h.engine.start(); h.engine.dispose();
    const next = new UploadEngine({ api: h.api, put: h.put, store: h.store, windowOpen: true });
    await next.restore(); const row = [...next.rows.values()][0]!;
    assert.equal(row.file, undefined); assert.equal(row.plan.parts.length, 1); assert.equal(row.loaded, PART_BYTES);
    await next.select([syntheticFile(PART_BYTES + 3, "synthetic.jpg", 8)]); assert.equal(row.file, undefined);
    await next.select([file]); assert.ok(row.file); const before = h.puts.length;
    await next.start(); assert.equal(h.puts.length - before, 1); assert.equal(h.sessions.size, 1); assert.equal(row.state, "awaiting");
  });
  it("hides stale plans from another user and blocks overwriting them until explicitly forgotten", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]);
    const other = new UploadEngine({ api: async () => { throw new UploadFailure("permission"); }, put: h.put, store: h.store, windowOpen: true });
    await other.restore(); assert.equal(other.rows.size, 0); assert.equal(other.ready, false);
    await other.select([syntheticFile()]); assert.equal(other.rows.size, 0);
    other.forgetSavedPlan(); assert.equal(other.ready, true); assert.equal(h.store.read(), null);
  });
  it("cannot read recovery data saved for another organization/event context", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]);
    assert.equal(new UploadPlanStore(h.storage, OWNER, EVENT, ORG).read(), null);
    const manifest = JSON.parse(h.storage.getItem(h.store.key)!); manifest.orgId = EVENT;
    h.storage.setItem(h.store.key, JSON.stringify(manifest)); assert.throws(() => h.store.read(), /saved/);
  });
  it("rejects corrupt, unversioned, oversized and tampered recovery records", async () => {
    for (const value of ["{", JSON.stringify({ version: 2 }), "x".repeat(100_001)]) {
      const storage = new MemoryPlanStorage(); const store = new UploadPlanStore(storage, OWNER, ORG, EVENT); storage.setItem(store.key, value); assert.throws(() => store.read());
    }
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]);
    const f = h.engine.plan.files[0]!; f.parts = [{ partNumber: 2, etag: ETAG_VALUE }]; h.store.save(h.engine.plan); assert.throws(() => h.store.read());
  });
  it("persists only versioned non-secret plan data, with O(1) part checkpoints", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const saved = [...h.storage.data.values()].join("\n"); assert.doesNotMatch(saved, /https:|temporary|capability|accessToken|cookie|provider|data:|blob:/i);
    assert.match(saved, /partNumber/); assert.match(saved, /hashes/); assert.match(saved, /version/);
    const before = h.storage.writes; h.store.saveFile(h.engine.plan.batchId, h.engine.plan.files[0]!); assert.equal(h.storage.writes - before, 1);
  });
  it("uses byte fingerprints stronger than name, size and modification time", async () => {
    assert.notDeepEqual(await fingerprint(syntheticFile(100, "x.jpg", 1)), await fingerprint(syntheticFile(100, "x.jpg", 2)));
    assert.deepEqual(await fingerprint(syntheticFile(100)), await fingerprint(syntheticFile(100)));
  });
  it("respects the server's original 24-hour expiry and never substitutes a new session", async () => {
    let now = Date.now(); let reject = true;
    const h = harness({ now: () => now, put: async () => { if (reject) throw new UploadFailure("storage"); return ETAG_VALUE; } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const row = [...h.engine.rows.values()][0]!; const expiry = row.plan.expiresAt;
    now += 86400_001; reject = false; await h.engine.start();
    assert.equal(row.state, "expired"); assert.equal(row.plan.expiresAt, expiry); assert.equal(h.sessions.size, 1); assert.equal(h.puts.length, 1);
  });
  it("explicit cancellation aborts after an in-flight metadata request settles", async () => {
    let release!: () => void;
    const h = harness({ intercept: async c => { if (c.operation === "createSession") await new Promise<void>(r => { release = r; }); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const run = h.engine.start(); await until(() => !!release);
    const row = [...h.engine.rows.values()][0]!; const cancel = h.engine.cancel(row.plan.id); release(); await Promise.all([run, cancel]);
    assert.equal(h.sessions.get(row.plan.id)?.status, "aborted"); assert.equal(h.puts.length, 0);
    assert.equal(h.commands.filter(c => c.operation === "abortUpload").length, 1);
  });
  it("coalesces repeated cancellation clicks, including a pending abort", async () => {
    let release!: () => void;
    const h = harness({ put: async () => { throw new UploadFailure("storage"); }, intercept: async c => { if (c.operation === "abortUpload") await new Promise<void>(r => { release = r; }); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); const id = [...h.engine.rows.keys()][0]!;
    const cancel = h.engine.cancel(id); await until(() => !!release); await h.engine.cancel(id);
    assert.equal(h.commands.filter(c => c.operation === "abortUpload").length, 1); release(); await cancel;
    assert.equal(h.engine.cancelling.size, 0);
  });
  it("can abandon a completely cancelled local selection before any session was created", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); const previous = h.engine.plan.batchId;
    await h.engine.cancel([...h.engine.rows.keys()][0]!); assert.equal(h.engine.canNewBatch, true); h.engine.newBatch();
    assert.equal(h.engine.rows.size, 0); assert.notEqual(h.engine.plan.batchId, previous); assert.equal(h.sessions.size, 0);
  });
  it("allows explicit cancellation of owned remote sessions whose local fingerprints are missing", async () => {
    const h = harness({ put: async () => { throw new UploadFailure("storage"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); const id = [...h.engine.rows.keys()][0]!;
    h.engine.rows.clear(); h.engine.plan.files = []; await h.engine.cancelRemote(id);
    assert.equal(h.sessions.get(id)?.status, "aborted");
  });
  it("does not abort a transfer whose completion was already in flight when Cancel was selected", async () => {
    let release!: () => void;
    const h = harness({ intercept: async c => { if (c.operation === "completeUpload") await new Promise<void>(r => { release = r; }); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const run = h.engine.start(); await until(() => !!release);
    const row = [...h.engine.rows.values()][0]!; const cancel = h.engine.cancel(row.plan.id); release(); await Promise.all([run, cancel]);
    assert.equal(row.state, "awaiting"); assert.equal(h.commands.some(c => c.operation === "abortUpload"), false); assert.equal(h.engine.cancelling.size, 0);
  });
  it("aborts active browser requests on unmount and never calls server abort implicitly", async () => {
    let aborted = 0;
    const h = harness({ put: async (_url, _blob, signal) => new Promise((_resolve, reject) => signal.addEventListener("abort", () => { aborted++; reject(new DOMException("Paused", "AbortError")); }, { once: true })) });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const run = h.engine.start(); await until(() => h.puts.length === 1); h.engine.dispose(); await run;
    assert.equal(aborted, 1); assert.equal(h.engine.active.size, 0); assert.equal(h.commands.some(c => c.operation === "abortUpload"), false);
  });
  it("pauses if recovery storage becomes unavailable instead of completing without a checkpoint", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]);
    h.storage.setItem = () => { throw new Error("storage unavailable"); };
    await h.engine.start(); assert.equal(h.puts.length, 0); assert.match(h.engine.message, /metadata could not be saved/);
  });
});

describe("window, authorization changes, validation and sealing", () => {
  it("a closed window blocks creation, signing and completion without changing event status", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); h.setOpen(false); await h.engine.start();
    assert.equal(h.engine.windowOpen, false); assert.deepEqual(h.commands.map(c => c.operation), ["window"]); assert.equal(h.sessions.size, 0);
  });
  it("handles a window closing after a successful PUT without treating bytes as accepted", async () => {
    const h = harness({ put: async () => { h.setOpen(false); return ETAG_VALUE; } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const row = [...h.engine.rows.values()][0]!; assert.equal(row.state, "retryable"); assert.equal(row.plan.parts.length, 1); assert.equal(h.engine.batch?.originalCount, 0);
    h.setOpen(true); await h.engine.start(); assert.equal(row.state, "awaiting"); assert.equal(h.puts.length, 1);
  });
  for (const code of ["authentication", "permission", "conflict"] as const) it(`stops issuing new upload work after ${code} during signing`, async () => {
    const h = harness({ intercept: c => { if (c.operation === "signPart") throw new UploadFailure(code); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    assert.equal(h.puts.length, 0); assert.equal(h.commands.some(c => c.operation === "completeUpload"), false); assert.equal(h.sessions.size, 1);
  });
  for (const validationStatus of ["pending", "accepted", "duplicate", "rejected", "failed"] as const) it(`renders authoritative ${validationStatus} separately from transfer completion`, async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const s = [...h.sessions.values()][0]!; s.validationStatus = validationStatus; s.validationErrorCode = validationStatus === "rejected" ? "invalid_image" : validationStatus === "duplicate" ? "duplicate" : null;
    await h.engine.refresh(); const row = [...h.engine.rows.values()][0]!;
    assert.equal(row.state, validationStatus === "pending" ? "awaiting" : validationStatus); assert.equal(row.session?.validationErrorCode, s.validationErrorCode); assert.equal(h.engine.batch?.originalCount, 0);
  });
  it("maps only public rejection codes to fixed messages", () => {
    for (const code of VALIDATION_CODES) { assert.ok(validationMessage(code)); assert.doesNotMatch(validationMessage(code), /https:|SELECT|object_key|Bearer/); }
  });
  it("seals a transfer-completed batch even while validation is pending", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]);
    assert.equal(h.engine.canSeal, false); await h.engine.start(); assert.equal(h.engine.canSeal, true);
    h.setOpen(false); await h.engine.seal(); assert.equal(h.engine.batch?.status, "processing"); assert.equal([...h.engine.rows.values()][0]!.state, "awaiting");
    const oldBatch = h.engine.plan.batchId; h.engine.newBatch(); assert.notEqual(h.engine.plan.batchId, oldBatch); assert.equal(h.engine.rows.size, 0);
  });
  it("handles a seal 409 without claiming reconciliation", async () => {
    const h = harness({ intercept: c => { if (c.operation === "completeBatch") throw new UploadFailure("conflict"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); await h.engine.seal();
    assert.equal(h.engine.batch?.status, "uploading"); assert.match(h.engine.message, /changed/);
  });
  it("does not invent a validation outcome for a completed receipt", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const s = [...h.sessions.values()][0]!; s.validationStatus = null; assert.equal(sessionState(s), "awaiting");
  });
});

describe("bounded work and large lists", () => {
  it("keeps both PUTs and metadata calls bounded at three active operations", async () => {
    let apiActive = 0, apiPeak = 0, putActive = 0, putPeak = 0;
    const h = harness({ intercept: async () => { apiActive++; apiPeak = Math.max(apiPeak, apiActive); await new Promise(r => setTimeout(r, 1)); apiActive--; }, put: async (_url, blob, _signal, progress) => { putActive++; putPeak = Math.max(putPeak, putActive); await new Promise(r => setTimeout(r, 2)); progress(blob.size); putActive--; return ETAG_VALUE; } });
    await h.engine.restore(); await h.engine.select(Array.from({ length: 30 }, (_, i) => syntheticFile(1, `synthetic-${i}.jpg`))); await h.engine.start();
    assert.ok(apiPeak <= 3); assert.equal(putPeak, 3); assert.equal(h.sessions.size, 30); assert.equal(h.engine.active.size, 0);
  });
  it("pausing a queued file keeps it out of the current worker run", async () => {
    let release!: () => void;
    const barrier = new Promise<void>(r => { release = r; });
    const h = harness({ put: async () => { await barrier; return ETAG_VALUE; } });
    await h.engine.restore(); await h.engine.select(Array.from({ length: 4 }, (_, i) => syntheticFile(1, `synthetic-${i}.jpg`))); const run = h.engine.start();
    await until(() => h.puts.length === 3); const fourth = [...h.engine.rows.values()][3]!; h.engine.pause(fourth.plan.id); release(); await run;
    assert.equal(h.sessions.size, 3); assert.equal(fourth.state, "paused");
  });
  it("does no automatic validation polling and refreshes the whole batch with bounded calls", async () => {
    const h = harness(); await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const before = h.commands.length; await new Promise(r => setTimeout(r, 20)); assert.equal(h.commands.length, before);
    await h.engine.refresh(); assert.deepEqual(h.commands.slice(before).map(c => c.operation), ["window", "batch"]);
    assert.ok(h.commands.every(c => !String(c.operation).includes("pipeline")));
  });
});

describe("upload API admission (P3-026)", () => {
  it("never has more than two upload API calls in flight", async () => {
    let inFlight = 0, peak = 0;
    const h = harness({ intercept: async () => { inFlight++; peak = Math.max(peak, inFlight); await new Promise(r => setTimeout(r, 2)); inFlight--; } });
    await h.engine.restore(); await h.engine.select([syntheticFile(1, "a.jpg"), syntheticFile(1, "b.jpg"), syntheticFile(1, "c.jpg"), syntheticFile(1, "d.jpg")]);
    await h.engine.start();
    assert.ok([...h.engine.rows.values()].every(r => r.state === "awaiting"));
    assert.equal(peak, 2);
  });
  it("retries a busy 503 and finishes the upload", async () => {
    let busy = 2;
    const h = harness({ busyRetryDelaysMs: [1, 1, 1], intercept: c => { if (c.operation === "signPart" && busy-- > 0) throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    assert.equal([...h.engine.rows.values()][0]!.state, "awaiting");
    assert.equal(h.commands.filter(c => c.operation === "signPart").length, 3);
  });
  it("gives up after the retry delays and leaves the file retryable", async () => {
    const h = harness({ busyRetryDelaysMs: [1, 1], intercept: c => { if (c.operation === "signPart") throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const row = [...h.engine.rows.values()][0]!;
    assert.equal(row.state, "retryable"); assert.equal(row.error, "unavailable");
    assert.equal(h.commands.filter(c => c.operation === "signPart").length, 3);
  });
  it("does not retry other failures", async () => {
    const h = harness({ busyRetryDelaysMs: [1, 1, 1], intercept: c => { if (c.operation === "signPart") throw new UploadFailure("invalid"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    assert.equal(h.commands.filter(c => c.operation === "signPart").length, 1);
  });
  it("stops waiting when the file is paused", async () => {
    const h = harness({ busyRetryDelaysMs: [60_000], intercept: c => { if (c.operation === "signPart") throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const job = h.engine.start();
    await until(() => h.commands.some(c => c.operation === "signPart"));
    const id = [...h.engine.rows.keys()][0]!; h.engine.pause(id); await job;
    assert.equal(h.engine.rows.get(id)!.state, "paused");
    assert.equal(h.commands.filter(c => c.operation === "signPart").length, 1);
  });
  it("stops waiting on pause all and when the page closes", async () => {
    for (const stop of [(e: UploadEngine) => e.pauseAll(), (e: UploadEngine) => e.lifetime.abort()]) {
      const h = harness({ busyRetryDelaysMs: [60_000], intercept: c => { if (c.operation === "signPart") throw new UploadFailure("unavailable"); } });
      await h.engine.restore(); await h.engine.select([syntheticFile()]); const job = h.engine.start();
      await until(() => h.commands.some(c => c.operation === "signPart"));
      stop(h.engine); await job;
      assert.equal(h.commands.filter(c => c.operation === "signPart").length, 1);
    }
  });
  it("replays a session create whose first response was lost", async () => {
    let lost = true;
    const h = harness({ busyRetryDelaysMs: [1], intercept: async c => { if (c.operation === "createSession" && lost) { lost = false; await Promise.resolve(); throw new UploadFailure("unavailable"); } } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const creates = h.commands.filter(c => c.operation === "createSession");
    assert.equal(creates.length, 2); assert.deepEqual(creates[0], creates[1]);
    assert.equal([...h.engine.rows.values()][0]!.state, "awaiting");
  });
});
