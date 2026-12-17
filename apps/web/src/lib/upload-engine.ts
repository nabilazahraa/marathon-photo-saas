import { API_CONCURRENCY, BUSY_RETRY_DELAYS_MS, fileProblem, hexToBase64, partRanges, UPLOAD_CONCURRENCY, MAX_FILES, ETAG, UploadFailure, type UploadBatch, type UploadSession, type UploadWindow, type SignedPart, type UploadErrorCode } from "./upload-contract.ts";
import { fingerprint, UploadPlanStore, type FilePlan, type UploadPlan } from "./upload-storage.ts";
import type { PutPart, UploadApi } from "./upload-transport.ts";

/** Abortable wait: rejects with the pause AbortError as soon as the signal aborts. */
function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new DOMException("Paused", "AbortError")); return; }
    const timer = setTimeout(() => { signal.removeEventListener("abort", stop); resolve(); }, ms);
    const stop = () => { clearTimeout(timer); reject(new DOMException("Paused", "AbortError")); };
    signal.addEventListener("abort", stop, { once: true });
  });
}
export type FileState = "queued" | "creating" | "uploading" | "paused" | "retryable" | "awaiting" | "accepted" | "duplicate" | "rejected" | "failed" | "aborted" | "expired";
export const stateLabel: Record<FileState, string> = { queued: "Queued", creating: "Creating session", uploading: "Uploading", paused: "Paused · reselect original if needed", retryable: "Retryable failure", awaiting: "Transfer completed · awaiting validation", accepted: "Accepted", duplicate: "Duplicate", rejected: "Rejected", failed: "Validation failed", aborted: "Aborted", expired: "Expired" };
export interface UploadRow { plan: FilePlan; file?: File; state: FileState; loaded: number; session?: UploadSession; error?: UploadErrorCode }
const terminal = (s: FileState) => ["awaiting", "accepted", "duplicate", "rejected", "failed", "aborted", "expired"].includes(s);
export function sessionState(s: UploadSession): FileState {
  if (s.status === "aborted" || s.status === "expired") return s.status;
  if (s.status === "completed") return s.validationStatus === "accepted" || s.validationStatus === "duplicate" || s.validationStatus === "rejected" || s.validationStatus === "failed" ? s.validationStatus : "awaiting";
  return "paused";
}
const localKey = (f: Pick<File, "name" | "size" | "lastModified">) => JSON.stringify([f.name, f.size, f.lastModified]);

/** Three sequential file workers; one authorized signing request and PUT at a time per file. */
export class UploadEngine {
  readonly api: UploadApi;
  readonly put: PutPart;
  readonly store: UploadPlanStore;
  readonly rows = new Map<string, UploadRow>();
  readonly lifetime = new AbortController();
  readonly active = new Map<string, { controller: AbortController; done: Promise<void> }>();
  readonly cancelling = new Set<string>();
  previousBatches: UploadBatch[] = [];
  reviewingPrevious = false;
  plan: UploadPlan;
  batch: UploadBatch | null = null;
  windowOpen: boolean;
  running = false;
  selecting = false;
  ready = false;
  message = "";
  selectionIssues: { name: string; size: number; reason: string }[] = [];
  /** P6-025, display only: what the last selection did, for the page to word. */
  selection: { added: number; matched: number; skipped: number; full: number } | null = null;
  onChange: () => void = () => {};
  #stop = false;
  #disposed = false;
  #paused = new Set<string>();
  #calls = 0;
  #waiters: (() => void)[] = [];
  #busyDelays: readonly number[];
  constructor(options: { api: UploadApi; put: PutPart; store: UploadPlanStore; windowOpen: boolean; busyRetryDelaysMs?: readonly number[] }) {
    this.api = options.api; this.put = options.put; this.store = options.store; this.windowOpen = options.windowOpen;
    this.#busyDelays = options.busyRetryDelaysMs ?? BUSY_RETRY_DELAYS_MS;
    this.plan = { version: 1, orgId: this.store.orgId, eventId: this.store.eventId, batchId: crypto.randomUUID(), files: [] };
  }
  notify(): void { if (!this.#disposed) this.onChange(); }
  /** `stop` (a file's pause/cancel signal) ends any retry wait at once; the request itself only follows the engine lifetime. */
  async call<T>(command: Parameters<UploadApi>[0], stop?: AbortSignal): Promise<T> {
    const halt = stop ? AbortSignal.any([this.lifetime.signal, stop]) : this.lifetime.signal;
    if (this.#calls >= API_CONCURRENCY) await new Promise<void>(resolve => this.#waiters.push(resolve));
    else this.#calls++;
    try {
      // "unavailable" covers a busy API (503 before any work) but also timeouts, 5xx and network
      // failures, where the server may already have done the work. Every upload command is
      // replay-safe (stable batch/session ids, idempotent create/complete/abort, re-signing,
      // reads), so retrying a few times with back-off is safe.
      for (let attempt = 0; ; attempt++) {
        halt.throwIfAborted();
        try { return await this.api<T>(command, this.lifetime.signal); }
        catch (error) {
          const delay = this.#busyDelays[attempt];
          if (!(error instanceof UploadFailure && error.code === "unavailable") || delay === undefined) throw error;
          await wait(delay + Math.random() * delay * 0.25, halt);
        }
      }
    }
    finally { const next = this.#waiters.shift(); if (next) next(); else this.#calls--; }
  }
  fail(error: unknown): void { this.message = error instanceof UploadFailure ? error.message : "The upload operation could not finish. Refresh results and retry."; this.notify(); }
  async restore(): Promise<void> {
    let verified = false;
    try {
      const plan = this.store.read();
      if (plan) {
        // No saved filenames/results are displayed until this exact user's live batch
        // ownership, tenant and event assignment have been checked by FastAPI.
        const batch = await this.call<UploadBatch>({ operation: "batch", batchId: plan.batchId });
        if (this.#disposed) return;
        this.plan = plan;
        for (const f of plan.files) this.rows.set(f.id, { plan: f, state: f.cancelRequested ? "retryable" : "paused", loaded: 0 });
        this.applyBatch(batch);
        this.message = "Saved batch verified. Reselect original files to resume unfinished transfers; completed parts will be reused.";
      }
      verified = true;
    } catch (e) { this.fail(e); }
    finally { if (!this.#disposed) { this.ready = verified; this.notify(); } }
  }
  forgetSavedPlan(): void {
    if (this.ready || this.running) return;
    try { const saved = this.store.read(); if (saved) this.store.clear(saved); else this.store.storage.removeItem(this.store.key); }
    catch { try { this.store.storage.removeItem(this.store.key); } catch { this.fail(new UploadFailure("persistence")); return; } }
    this.ready = true; this.message = "Local recovery metadata forgotten. Existing server sessions are not aborted or removed."; this.notify();
  }
  get capacityUsed(): number { return new Set([...this.rows.keys(), ...(this.batch?.sessions.map(s => s.id) ?? [])]).size; }
  get canSeal(): boolean {
    return !!this.batch && this.batch.status === "uploading" && !this.running && !this.selecting && !this.cancelling.size && (this.rows.size > 0 || this.batch.sessions.length > 0) && [...this.rows.values()].every(r => terminal(r.state)) && this.batch.sessions.every(s => s.status === "completed" || s.status === "aborted" || s.status === "expired");
  }
  get canNewBatch(): boolean {
    return !this.running && !this.selecting && !this.cancelling.size && (this.batch ? this.batch.status !== "uploading" : this.rows.size > 0 && [...this.rows.values()].every(r => !r.plan.sessionAttempted && r.state === "aborted"));
  }
  async select(files: readonly File[]): Promise<void> {
    if (!this.ready || this.selecting || this.running || this.cancelling.size || this.#disposed) return;
    this.selecting = true; this.message = "Checking file identity…"; this.notify();
    let added = 0, matched = 0, skipped = 0, full = 0;
    const problems = new Set<string>();
    this.selectionIssues = []; this.selection = null;
    let used = this.capacityUsed;
    const index = new Map([...this.rows.values()].map(r => [localKey(r.plan), r]));
    try {
      if (files.length > MAX_FILES) throw new UploadFailure("capacity");
      for (const file of files) {
        this.lifetime.signal.throwIfAborted();
        const problem = fileProblem(file);
        if (problem) { problems.add(problem); this.selectionIssues.push({ name: file.name, size: file.size, reason: problem }); continue; }
        const existing = index.get(localKey(file));
        if (!existing && (used >= MAX_FILES || (this.batch && this.batch.status !== "uploading"))) { problems.add("This batch cannot accept more files. Seal it and start a new batch."); full++; continue; }
        const hashes = await fingerprint(file, this.lifetime.signal);
        if (existing) {
          if (JSON.stringify(hashes) !== JSON.stringify(existing.plan.hashes)) { problems.add(new UploadFailure("mismatch").message); this.selectionIssues.push({ name: file.name, size: file.size, reason: new UploadFailure("mismatch").message }); continue; }
          if (terminal(existing.state)) { skipped++; continue; }
          existing.file = file; existing.state = "paused"; matched++; continue;
        }
        const f: FilePlan = { id: crypto.randomUUID(), name: file.name, size: file.size, lastModified: file.lastModified, hashes, parts: [], sessionAttempted: false, expiresAt: null, cancelRequested: false };
        const row: UploadRow = { plan: f, file, state: "queued", loaded: 0 };
        this.rows.set(f.id, row); this.plan.files.push(f); index.set(localKey(file), row); added++; used++;
      }
      this.store.save(this.plan);
      this.selection = { added, matched, skipped, full };
      this.message = `${added} added · ${matched} matched · ${skipped} already selected or finished. ${[...problems].join(" ")}`;
    } catch (e) { this.fail(e); }
    finally { this.selecting = false; this.notify(); }
  }
  applySession(row: UploadRow, session: UploadSession): void {
    if (session.id !== row.plan.id || session.uploadBatchId !== this.plan.batchId) throw new UploadFailure("permission");
    row.session = session; row.plan.expiresAt = session.expiresAt;
    const state = sessionState(session);
    if (state === "paused" && row.plan.cancelRequested) row.state = "retryable";
    else if (state !== "paused" || !["queued", "retryable"].includes(row.state)) row.state = state;
    row.loaded = session.status === "completed" ? row.plan.size : this.confirmedBytes(row);
    this.store.saveFile(this.plan.batchId, row.plan);
  }
  applyBatch(batch: UploadBatch): void {
    if (batch.id !== this.plan.batchId || batch.eventId !== this.plan.eventId) throw new UploadFailure("permission");
    this.batch = batch;
    for (const s of batch.sessions) { const row = this.rows.get(s.id); if (row) this.applySession(row, s); }
    const present = new Set(batch.sessions.map(s => s.id));
    for (const row of this.rows.values()) {
      if (!row.plan.cancelRequested || present.has(row.plan.id)) continue;
      // Only a successful, scope-checked complete batch read establishes absence.
      // Retain the attempted ID and cancellation intent: an ambiguous create can
      // still arrive late. Batch sealing serializes against new session creation.
      if (row.session || row.plan.parts.length) throw new UploadFailure("invalid");
      row.state = "aborted"; row.error = undefined; row.loaded = 0; row.file = undefined;
    }
  }
  confirmedBytes(row: UploadRow): number {
    const numbers = new Set(row.plan.parts.map(p => p.partNumber));
    return partRanges(row.plan.size).reduce((sum, p) => sum + (numbers.has(p.partNumber) ? p.end - p.start : 0), 0);
  }
  pause(id: string): void {
    const row = this.rows.get(id); if (!row || terminal(row.state)) return;
    this.#paused.add(id); row.state = "paused"; this.active.get(id)?.controller.abort(); this.notify();
  }
  pauseAll(): void { this.#stop = true; for (const row of this.rows.values()) this.pause(row.plan.id); }
  async start(ids?: readonly string[]): Promise<void> {
    if (!this.ready || this.running || this.selecting || this.cancelling.size || this.#disposed) return;
    const queue = [...this.rows.values()].filter(r => (!ids || ids.includes(r.plan.id)) && !terminal(r.state) && !!r.file && !r.plan.cancelRequested);
    if (!queue.length) { this.message = "Reselect the exact originals for unfinished uploads."; this.notify(); return; }
    for (const row of queue) this.#paused.delete(row.plan.id);
    this.running = true; this.#stop = false; this.message = "Uploading. Transfers are separate from image validation."; this.notify();
    try {
      const window = await this.call<UploadWindow>({ operation: "window" }); this.windowOpen = window.isOpen;
      if (!window.isOpen) throw new UploadFailure("conflict");
      if (!this.batch) {
        this.store.save(this.plan); // Save stable batch/session IDs before any create request.
        this.applyBatch(await this.call<UploadBatch>({ operation: "createBatch", batchId: this.plan.batchId }));
      }
      if (!this.batch || this.batch.status !== "uploading") throw new UploadFailure("conflict");
      let next = 0;
      await Promise.all(Array.from({ length: Math.min(UPLOAD_CONCURRENCY, queue.length) }, async () => {
        while (!this.#stop && !this.#disposed) {
          const row = queue[next++]; if (!row) return;
          if (row.plan.cancelRequested || this.#paused.has(row.plan.id) || terminal(row.state)) continue;
          const controller = new AbortController();
          // Assign before running, so pause/cancel can always find the active task.
          const done = Promise.resolve().then(() => this.upload(row, controller));
          this.active.set(row.plan.id, { controller, done });
          await done; this.active.delete(row.plan.id);
        }
      }));
      if (!this.#disposed) this.applyBatch(await this.call<UploadBatch>({ operation: "batch", batchId: this.plan.batchId }));
    } catch (e) { this.fail(e); }
    finally { this.running = false; this.notify(); }
  }
  async upload(row: UploadRow, controller: AbortController): Promise<void> {
    const check = () => { this.lifetime.signal.throwIfAborted(); controller.signal.throwIfAborted(); if (row.plan.cancelRequested) throw new DOMException("Paused", "AbortError"); };
    try {
      check(); row.error = undefined;
      if (row.plan.sessionAttempted) {
        // Session creation is replayed with the SAME id if its prior response was lost.
        // It also safely reports a completed/aborted/expired receipt.
        const s = await this.call<UploadSession>({ operation: "createSession", batchId: this.plan.batchId, uploadId: row.plan.id, sourceFilename: row.plan.name }, controller.signal);
        this.applySession(row, s);
      } else {
        row.state = "creating"; row.plan.sessionAttempted = true;
        this.store.saveFile(this.plan.batchId, row.plan); this.notify();
        this.applySession(row, await this.call<UploadSession>({ operation: "createSession", batchId: this.plan.batchId, uploadId: row.plan.id, sourceFilename: row.plan.name }, controller.signal));
      }
      check();
      // GET recovers any durable completion and dispatches existing pending validation.
      this.applySession(row, await this.call<UploadSession>({ operation: "session", uploadId: row.plan.id }, controller.signal));
      if (terminal(row.state)) return;
      // The server's clock and durable status decide expiry; a skewed browser clock
      // must not extend or prematurely expire the original session lifetime.
      for (const range of partRanges(row.plan.size)) {
        check();
        if (row.plan.parts.some(p => p.partNumber === range.partNumber)) continue;
        row.state = "uploading"; row.loaded = this.confirmedBytes(row); this.notify();
        // The URL is bound to this exact slice: S3 refuses any other length or SHA-256 (P3-024).
        const checksumSha256 = hexToBase64(row.plan.hashes[range.partNumber - 1]!);
        const signed = await this.call<SignedPart>({ operation: "signPart", uploadId: row.plan.id, partNumber: range.partNumber, contentLength: range.end - range.start, checksumSha256 }, controller.signal);
        check();
        if (signed.partNumber !== range.partNumber) throw new UploadFailure("invalid");
        const confirmed = this.confirmedBytes(row);
        const etag = await this.put(signed.url, row.file!.slice(range.start, range.end), controller.signal, loaded => { row.loaded = confirmed + Math.max(0, Math.min(loaded, range.end - range.start)); this.notify(); }, checksumSha256);
        if (!ETAG.test(etag)) throw new UploadFailure("etag");
        row.plan.parts.push({ partNumber: range.partNumber, etag }); row.plan.parts.sort((a, b) => a.partNumber - b.partNumber);
        // Checkpoint the actual ETag before advancing; a lost response re-PUTs this part.
        this.store.saveFile(this.plan.batchId, row.plan); row.loaded = this.confirmedBytes(row); check();
      }
      check();
      if (row.plan.parts.length !== partRanges(row.plan.size).length) throw new UploadFailure("invalid");
      this.applySession(row, await this.call<UploadSession>({ operation: "completeUpload", uploadId: row.plan.id, parts: row.plan.parts.map(p => ({ ...p, checksumSha256: hexToBase64(row.plan.hashes[p.partNumber - 1]!) })) }, controller.signal));
    } catch (e) {
      row.loaded = this.confirmedBytes(row);
      if (controller.signal.aborted || this.#disposed || this.lifetime.signal.aborted) row.state = "paused";
      else {
        row.state = "retryable"; row.error = e instanceof UploadFailure ? e.code : "unavailable";
        if (["authentication", "permission", "conflict", "persistence"].includes(row.error)) { this.pauseAll(); row.state = "retryable"; }
        this.fail(e);
      }
    } finally { this.notify(); }
  }
  async cancel(id: string): Promise<void> {
    const row = this.rows.get(id); if (!row || terminal(row.state) || this.cancelling.has(id)) return;
    this.cancelling.add(id); this.notify();
    try {
      row.plan.cancelRequested = true; this.store.saveFile(this.plan.batchId, row.plan);
      this.pause(id); await this.active.get(id)?.done;
      if (row.plan.sessionAttempted) {
        // 404/403 from a session or abort request is deliberately NOT evidence of
        // nonexistence. The owned batch read works even with a closed window.
        this.applyBatch(await this.call<UploadBatch>({ operation: "batch", batchId: this.plan.batchId }));
        const session = this.batch!.sessions.find(s => s.id === id);
        if (!session) { this.message = "Cancelled locally; no session exists in the authorized batch snapshot. Sealing will recheck for late creation."; return; }
        if (session.status === "completed") { this.message = "This transfer already completed. Its validation result can be refreshed."; return; }
        this.applySession(row, await this.call<UploadSession>({ operation: "abortUpload", uploadId: id }));
        this.applyBatch(await this.call<UploadBatch>({ operation: "batch", batchId: this.plan.batchId }));
      } else { row.state = "aborted"; row.file = undefined; }
      this.message = "Upload cancelled. Cancelled sessions still consume batch capacity.";
    } catch (e) { row.state = "retryable"; this.fail(e); }
    finally { this.cancelling.delete(id); this.notify(); }
  }
  async cancelRemote(id: string): Promise<void> {
    if (this.running || this.rows.has(id) || this.cancelling.has(id) || !this.batch?.sessions.some(s => s.id === id && ["initiated", "uploading"].includes(s.status))) return;
    this.cancelling.add(id); this.notify();
    try {
      await this.call<UploadSession>({ operation: "abortUpload", uploadId: id });
      this.applyBatch(await this.call<UploadBatch>({ operation: "batch", batchId: this.plan.batchId }));
    } catch (e) { this.fail(e); }
    finally { this.cancelling.delete(id); this.notify(); }
  }
  async refresh(): Promise<void> {
    if (this.running || this.selecting || this.cancelling.size || this.#disposed) return;
    try {
      const window = await this.call<UploadWindow>({ operation: "window" }); this.windowOpen = window.isOpen;
      if (this.batch) this.applyBatch(await this.call<UploadBatch>({ operation: "batch", batchId: this.plan.batchId }));
      this.message = "Upload window and validation results refreshed.";
    } catch (e) { this.fail(e); }
    this.notify();
  }
  async seal(): Promise<void> {
    if (!this.canSeal) return;
    try { this.applyBatch(await this.call<UploadBatch>({ operation: "completeBatch", batchId: this.plan.batchId })); this.message = "Batch sealed. Background validation and processing may still be pending."; }
    catch (e) {
      // A previously ambiguous creation may have committed after the absence
      // snapshot. A 409 is not a seal: reload ownership-checked receipts so its
      // durable cancellation intent can expose a retryable abort control.
      if (e instanceof UploadFailure && e.code === "conflict") {
        try { this.applyBatch(await this.call<UploadBatch>({ operation: "batch", batchId: this.plan.batchId })); }
        catch (reconciliationError) { this.fail(reconciliationError); this.notify(); return; }
      }
      this.fail(e);
    }
    this.notify();
  }
  newBatch(): void {
    if (!this.canNewBatch) return;
    try {
      // Keep a bounded, non-secret reference even while background validation is
      // pending. Results themselves are fetched live, never restored from storage.
      if (this.batch) this.store.rememberBatch(this.plan.batchId);
      this.store.clear(this.plan); this.rows.clear(); this.batch = null;
      this.plan = { ...this.plan, batchId: crypto.randomUUID(), files: [] }; this.message = "Ready for a new batch. Earlier results remain available through previous-batch review.";
    } catch (e) { this.fail(e); }
    this.notify();
  }
  async reviewPreviousBatches(): Promise<void> {
    if (this.reviewingPrevious || this.#disposed) return;
    this.reviewingPrevious = true; this.previousBatches = []; this.notify();
    try {
      const references = this.store.previousBatches();
      let denied = false;
      // Five references maximum, sequential through the existing shared semaphore.
      // Never show saved identifiers or cached results before live authorization.
      for (const reference of references) {
        try {
          const batch = await this.call<UploadBatch>({ operation: "batch", batchId: reference.batchId });
          if (batch.id !== reference.batchId || batch.eventId !== this.plan.eventId) throw new UploadFailure("permission");
          if (!this.#disposed) this.previousBatches.push(batch);
        } catch (e) {
          if (!(e instanceof UploadFailure) || e.code !== "permission") throw e;
          denied = true;
        }
      }
      this.message = denied ? "Some previous batches are no longer available to you. Their saved data was not displayed." : "Previous batch results refreshed from the server.";
    } catch (e) { this.previousBatches = []; this.fail(e); }
    finally { this.reviewingPrevious = false; this.notify(); }
  }
  dispose(): void { this.#disposed = true; this.pauseAll(); this.lifetime.abort(); this.onChange = () => {}; }
}
