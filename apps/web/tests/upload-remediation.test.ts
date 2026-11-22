import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { UploadEngine } from "../src/lib/upload-engine.ts";
import { PREVIOUS_BATCH_LIMIT, PREVIOUS_BATCH_TTL_MS, UploadPlanStore } from "../src/lib/upload-storage.ts";
import { UploadFailure, type UploadCommand } from "../src/lib/upload-contract.ts";
import { EVENT, ORG, OWNER, ETAG_VALUE, MemoryPlanStorage, harness, syntheticFile, until } from "./fakes/fake-upload.ts";

describe("failed/ambiguous session creation cancellation reconciliation", () => {
  it("cancels an attempted but never-persisted session and permits authoritative batch sealing", async () => {
    const h = harness({ intercept: c => { if (c.operation === "createSession") throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const row = [...h.engine.rows.values()][0]!; const id = row.plan.id; const batchId = h.engine.plan.batchId;
    assert.equal(row.plan.sessionAttempted, true); assert.equal(row.state, "retryable"); assert.equal(h.sessions.size, 0);
    await h.engine.cancel(id);
    assert.equal(row.state, "aborted"); assert.equal(row.plan.cancelRequested, true); assert.equal(row.plan.sessionAttempted, true);
    assert.equal(row.plan.id, id); assert.equal(h.engine.plan.batchId, batchId);
    assert.equal(h.commands.some(c => c.operation === "abortUpload"), false); assert.equal(h.engine.canSeal, true);
    await h.engine.seal(); assert.notEqual(h.engine.batch?.status, "uploading"); assert.equal(h.engine.canNewBatch, true);
  });
  it("reconfirms absent cancellation on reload without forgetting stable IDs", async () => {
    const h = harness({ intercept: c => { if (c.operation === "createSession") throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const id = [...h.engine.rows.keys()][0]!; await h.engine.cancel(id);
    const reloaded = new UploadEngine({ api: h.api, put: h.put, store: h.store, windowOpen: true }); await reloaded.restore();
    assert.equal(reloaded.rows.get(id)?.state, "aborted"); assert.equal(reloaded.canSeal, true); assert.equal(h.sessions.size, 0);
  });
  it("aborts the existing session when persistence succeeded but the creation response was lost", async () => {
    let loseResponse = true;
    const h = harness({ intercept: async c => {
      if (c.operation === "createSession" && loseResponse) { loseResponse = false; await h.api(c); throw new UploadFailure("unavailable"); }
    } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start();
    const row = [...h.engine.rows.values()][0]!; assert.equal(h.sessions.size, 1);
    await h.engine.cancel(row.plan.id);
    assert.equal(h.sessions.get(row.plan.id)?.status, "aborted"); assert.equal(row.state, "aborted");
    assert.equal(h.commands.filter(c => c.operation === "abortUpload").length, 1); assert.equal(h.sessions.size, 1);
  });
  for (const persist of [false, true]) it(`waits for an in-flight create before cancellation (persist=${persist})`, async () => {
    let release!: () => void;
    const h = harness({ intercept: async c => {
      if (c.operation === "createSession") { await new Promise<void>(r => { release = r; }); if (!persist) throw new UploadFailure("unavailable"); }
    } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); const upload = h.engine.start(); await until(() => !!release);
    const row = [...h.engine.rows.values()][0]!; const cancel = h.engine.cancel(row.plan.id);
    assert.equal(h.commands.some(c => c.operation === "abortUpload"), false);
    release(); await Promise.all([upload, cancel]);
    assert.equal(row.state, "aborted"); assert.equal(h.sessions.size, persist ? 1 : 0); assert.equal(h.puts.length, 0);
    assert.equal(h.commands.filter(c => c.operation === "abortUpload").length, persist ? 1 : 0);
  });
  for (const code of ["authentication", "permission", "unavailable"] as const) it(`does not treat ${code} during batch reconciliation as absence`, async () => {
    let deny = false;
    const h = harness({ intercept: c => { if (c.operation === "createSession") throw new UploadFailure("unavailable"); if (c.operation === "batch" && deny) throw new UploadFailure(code); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); deny = true;
    const row = [...h.engine.rows.values()][0]!; await h.engine.cancel(row.plan.id);
    assert.equal(row.state, "retryable"); assert.equal(row.plan.cancelRequested, true); assert.equal(h.engine.canSeal, false); assert.equal(h.engine.canNewBatch, false);
    assert.equal(h.commands.some(c => c.operation === "abortUpload"), false);
    deny = false; await h.engine.cancel(row.plan.id); assert.equal(row.state, "aborted");
  });
  for (const exists of [false, true]) it(`reconciles with a closed window without creating anything (exists=${exists})`, async () => {
    const h = harness(exists ? { put: async () => { throw new UploadFailure("storage"); } } : { intercept: c => { if (c.operation === "createSession") throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); h.setOpen(false);
    const row = [...h.engine.rows.values()][0]!; const before = h.commands.length; await h.engine.cancel(row.plan.id);
    assert.equal(row.state, "aborted"); assert.deepEqual(h.commands.slice(before).map(c => c.operation), exists ? ["batch", "abortUpload", "batch"] : ["batch"]);
    await h.engine.seal(); assert.notEqual(h.engine.batch?.status, "uploading");
  });
  it("retains cancellation intent if creation materializes after the absence snapshot", async () => {
    let failCreate = true;
    const h = harness({ intercept: c => { if (c.operation === "createSession" && failCreate) throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); const row = [...h.engine.rows.values()][0]!;
    await h.engine.cancel(row.plan.id); assert.equal(h.engine.canSeal, true);
    failCreate = false;
    const command: UploadCommand = { operation: "createSession", batchId: h.engine.plan.batchId, uploadId: row.plan.id, sourceFilename: row.plan.name };
    await h.api(command); // A delayed server request reaches the batch lock first.
    await h.engine.seal(); assert.equal(h.engine.batch?.status, "uploading"); assert.equal(row.state, "retryable"); assert.equal(h.engine.canSeal, false);
    await h.engine.cancel(row.plan.id); await h.engine.seal(); assert.notEqual(h.engine.batch?.status, "uploading");
    assert.equal(h.sessions.get(row.plan.id)?.status, "aborted"); assert.equal(h.sessions.size, 1);
  });
  it("successful sealing prevents a delayed new session from materializing", async () => {
    let failCreate = true;
    const h = harness({ intercept: c => { if (c.operation === "createSession" && failCreate) throw new UploadFailure("unavailable"); } });
    await h.engine.restore(); await h.engine.select([syntheticFile()]); await h.engine.start(); const row = [...h.engine.rows.values()][0]!;
    await h.engine.cancel(row.plan.id); await h.engine.seal(); failCreate = false;
    await assert.rejects(h.api({ operation: "createSession", batchId: h.engine.plan.batchId, uploadId: row.plan.id, sourceFilename: row.plan.name }), UploadFailure);
    assert.equal(h.sessions.size, 0);
  });
});

async function sealOne(h: ReturnType<typeof harness>, name: string) {
  await h.engine.select([syntheticFile(10, name)]); await h.engine.start(); await h.engine.seal();
  return h.engine.plan.batchId;
}

describe("previous-batch authorized result review", () => {
  it("keeps pending results accessible while continuing another batch and after reload", async () => {
    const h = harness(); await h.engine.restore(); const first = await sealOne(h, "first.jpg"); h.engine.newBatch();
    assert.equal(h.store.previousBatches()[0]?.batchId, first); assert.equal(h.engine.previousBatches.length, 0);
    await h.engine.select([syntheticFile(10, "second.jpg")]); await h.engine.start(); const second = h.engine.plan.batchId;
    await h.engine.reviewPreviousBatches(); assert.equal(h.engine.plan.batchId, second); assert.equal(h.engine.rows.size, 1);
    assert.equal(h.engine.previousBatches[0]?.id, first); assert.equal(h.engine.previousBatches[0]?.sessions[0]?.validationStatus, "pending");
    const reload = new UploadEngine({ api: h.api, put: h.put, store: h.store, windowOpen: true }); await reload.restore();
    assert.equal(reload.previousBatches.length, 0); await reload.reviewPreviousBatches();
    assert.equal(reload.previousBatches[0]?.id, first); assert.equal(reload.plan.batchId, second);
  });
  for (const outcome of ["pending", "accepted", "duplicate", "rejected", "failed"] as const) it(`manually refreshes an earlier batch's ${outcome} validation outcome`, async () => {
    const h = harness(); await h.engine.restore(); const first = await sealOne(h, "original.jpg"); const id = h.engine.plan.files[0]!.id; h.engine.newBatch();
    h.sessions.get(id)!.validationStatus = outcome;
    await h.engine.reviewPreviousBatches(); assert.equal(h.engine.previousBatches[0]?.id, first);
    assert.equal(h.engine.previousBatches[0]?.sessions[0]?.validationStatus, outcome);
  });
  it("retains multiple pending batches across repeated new-batch transitions with no active recovery plan", async () => {
    const h = harness(); await h.engine.restore();
    const first = await sealOne(h, "first.jpg"); h.engine.newBatch();
    const second = await sealOne(h, "second.jpg"); h.engine.newBatch();
    assert.equal(h.store.read(), null);
    const reload = new UploadEngine({ api: h.api, put: h.put, store: h.store, windowOpen: true }); await reload.restore(); await reload.reviewPreviousBatches();
    assert.deepEqual(reload.previousBatches.map(b => b.id), [second, first]);
    assert.ok(reload.previousBatches.every(b => b.sessions[0]?.validationStatus === "pending"));
  });
  it("clears previously displayed results before checking revoked authority", async () => {
    let denied = false; let release!: () => void;
    const h = harness({ intercept: async c => { if (c.operation === "batch" && denied) { await new Promise<void>(r => { release = r; }); throw new UploadFailure("permission"); } } });
    await h.engine.restore(); await sealOne(h, "original.jpg"); h.engine.newBatch(); await h.engine.reviewPreviousBatches(); assert.equal(h.engine.previousBatches.length, 1);
    denied = true; const refresh = h.engine.reviewPreviousBatches(); await until(() => !!release);
    assert.equal(h.engine.previousBatches.length, 0); release(); await refresh;
    assert.equal(h.engine.previousBatches.length, 0); assert.match(h.engine.message, /no longer available/);
  });
  it("never displays references from another user's storage when authorization is denied on reload", async () => {
    const h = harness(); await h.engine.restore(); await sealOne(h, "original.jpg"); h.engine.newBatch();
    const reload = new UploadEngine({ api: async () => { throw new UploadFailure("permission"); }, put: h.put, store: h.store, windowOpen: true });
    await reload.restore(); await reload.reviewPreviousBatches(); assert.deepEqual(reload.previousBatches, []);
    assert.equal(reload.rows.size, 0); assert.doesNotMatch(reload.message, /original\.jpg|[a-f0-9]{8}-/);
  });
  for (const field of ["eventId", "id"] as const) it(`rejects a prior response with mismatched ${field}`, async () => {
    const h = harness(); await h.engine.restore(); const id = await sealOne(h, "original.jpg"); h.engine.newBatch();
    const reload = new UploadEngine({ api: async <T>() => ({ ...h.getBatch(id), [field]: ORG }) as T, put: h.put, store: h.store, windowOpen: true });
    await reload.reviewPreviousBatches(); assert.deepEqual(reload.previousBatches, []);
  });
  it("does not keep cached results when authentication expires during review", async () => {
    let expired = false;
    const h = harness({ intercept: c => { if (c.operation === "batch" && expired) throw new UploadFailure("authentication"); } });
    await h.engine.restore(); await sealOne(h, "original.jpg"); h.engine.newBatch(); await h.engine.reviewPreviousBatches();
    assert.equal(h.engine.previousBatches.length, 1); expired = true; await h.engine.reviewPreviousBatches();
    assert.deepEqual(h.engine.previousBatches, []); assert.match(h.engine.message, /session has ended/);
  });
  it("shares the three-slot metadata limit with ongoing transfers and issues no automatic polls", async () => {
    let active = 0, peak = 0; let release!: () => void;
    const barrier = new Promise<void>(r => { release = r; });
    const h = harness({ intercept: async () => { active++; peak = Math.max(peak, active); await Promise.resolve(); active--; } });
    await h.engine.restore(); await sealOne(h, "prior.jpg"); h.engine.newBatch();
    const other = new UploadEngine({ api: h.api, put: async () => { await barrier; return ETAG_VALUE; }, store: h.store, windowOpen: true });
    await other.restore(); await other.select(Array.from({ length: 4 }, (_, i) => syntheticFile(10, `current-${i}.jpg`)));
    const run = other.start(); await until(() => other.active.size > 0); await other.reviewPreviousBatches();
    assert.equal(other.previousBatches.length, 1); assert.ok(peak <= 3); release(); await run;
    const count = h.commands.length; await new Promise(r => setTimeout(r, 20)); assert.equal(h.commands.length, count);
  });
  it("preserves the active batch when archiving references fails", async () => {
    const h = harness(); await h.engine.restore(); const id = await sealOne(h, "original.jpg");
    const originalSet = h.storage.setItem.bind(h.storage);
    h.storage.setItem = (key, value) => { if (key.endsWith("history-v1")) throw new Error("Storage unavailable"); originalSet(key, value); };
    h.engine.newBatch(); assert.equal(h.engine.plan.batchId, id); assert.equal(h.engine.rows.size, 1); assert.match(h.engine.message, /could not be saved/);
  });
});

describe("bounded non-secret previous-batch retention", () => {
  it("keeps the latest five IDs and expires them after a fixed seven days on read", () => {
    let now = 1000; const storage = new MemoryPlanStorage(); const store = new UploadPlanStore(storage, OWNER, ORG, EVENT, () => now);
    const ids = Array.from({ length: PREVIOUS_BATCH_LIMIT + 2 }, () => crypto.randomUUID());
    for (const id of ids) { store.rememberBatch(id); now++; }
    assert.deepEqual(store.previousBatches().map(r => r.batchId), ids.slice(-5).reverse());
    const before = store.previousBatches()[0]!.archivedAt; now += 1000; store.rememberBatch(ids.at(-1)!);
    assert.equal(store.previousBatches()[0]!.archivedAt, before);
    now += PREVIOUS_BATCH_TTL_MS; assert.deepEqual(store.previousBatches(), []);
    assert.deepEqual(JSON.parse(storage.getItem(`${store.key}:history-v1`)!).items, []);
  });
  it("separates contexts and never archives names, tokens, URLs, ETags, fingerprints or photo bytes", async () => {
    const h = harness(); await h.engine.restore(); await sealOne(h, "original.jpg"); h.engine.newBatch();
    const raw = h.storage.getItem(`${h.store.key}:history-v1`)!;
    assert.doesNotMatch(raw, /original|etag|hashes|url|token|cookie|provider|https:|parts|validation/i);
    assert.equal(new UploadPlanStore(h.storage, OWNER, EVENT, ORG).previousBatches().length, 0);
    const other = new UploadPlanStore(h.storage, "b".repeat(64), ORG, EVENT);
    assert.equal(other.previousBatches().length, 0);  // Another user on this browser sees nothing.
    assert.equal(other.read(), null);
    assert.throws(() => new UploadPlanStore(h.storage, "not-a-scope", ORG, EVENT));
    assert.equal(h.store.read(), null);
  });
  it("rejects malformed, foreign-context, oversized and future-dated history", () => {
    const storage = new MemoryPlanStorage(); const store = new UploadPlanStore(storage, OWNER, ORG, EVENT, () => 1000);
    for (const value of ["{", "x".repeat(2049), JSON.stringify({ version: 2 }), JSON.stringify({ version: 1, orgId: EVENT, eventId: EVENT, items: [] }), JSON.stringify({ version: 1, orgId: ORG, eventId: EVENT, items: [{ batchId: crypto.randomUUID(), archivedAt: 1001 }] })]) {
      storage.setItem(`${store.key}:history-v1`, value); assert.throws(() => store.previousBatches(), UploadFailure);
    }
  });
});
