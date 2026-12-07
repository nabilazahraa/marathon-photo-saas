import { UploadEngine } from "../../src/lib/upload-engine.ts";
import { PART_BYTES, MAX_FILE_BYTES, UploadFailure, type UploadBatch, type UploadCommand, type UploadSession } from "../../src/lib/upload-contract.ts";
import { UploadPlanStore, type PlanStorage } from "../../src/lib/upload-storage.ts";
import type { UploadApi, PutPart } from "../../src/lib/upload-transport.ts";

export const OWNER = "a".repeat(64);
export const ORG = "10000000-0000-4000-8000-000000000001";
export const EVENT = "20000000-0000-4000-8000-000000000001";
export const ETAG_VALUE = '"0123456789abcdef0123456789abcdef"';
export class MemoryPlanStorage implements PlanStorage {
  data = new Map<string, string>();
  writes = 0;
  getItem(key: string) { return this.data.get(key) ?? null; }
  setItem(key: string, value: string) { this.writes++; this.data.set(key, value); }
  removeItem(key: string) { this.data.delete(key); }
}
export const syntheticFile = (size = 10, name = "synthetic.jpg", fill = 7) => new File([new Uint8Array(size).fill(fill)], name, { type: "image/jpeg", lastModified: 1000 });
export function harness(options: { storage?: MemoryPlanStorage; put?: PutPart; intercept?: (command: UploadCommand) => void | Promise<void>; now?: () => number; busyRetryDelaysMs?: readonly number[] } = {}) {
  const storage = options.storage ?? new MemoryPlanStorage();
  const commands: UploadCommand[] = [];
  const sessions = new Map<string, UploadSession>();
  const puts: { url: string; blob: Blob; checksumSha256: string }[] = [];
  const batches = new Map<string, UploadBatch>();
  let open = true;
  const snapshot = <T>(v: T): T => structuredClone(v);
  const getBatch = (id: string) => {
    const b = batches.get(id); if (!b) throw new UploadFailure("permission");
    return snapshot({ ...b, sessions: [...sessions.values()].filter(s => s.uploadBatchId === id) });
  };
  const api: UploadApi = async <T>(c: UploadCommand, signal?: AbortSignal): Promise<T> => {
    signal?.throwIfAborted(); commands.push(snapshot(c)); await options.intercept?.(c);
    let result: unknown;
    switch (c.operation) {
      case "window": result = { eventId: EVENT, isOpen: open }; break;
      case "createBatch":
        if (!open) throw new UploadFailure("conflict");
        if (!batches.has(c.batchId)) batches.set(c.batchId, { id: c.batchId, eventId: EVENT, status: "uploading", originalCount: 0, validationPendingCount: 0, rejectedCount: 0, duplicateCount: 0, validationFailedCount: 0, sessions: [] });
        result = getBatch(c.batchId); break;
      case "batch": result = getBatch(c.batchId); break;
      case "completeBatch": {
        const b = getBatch(c.batchId);
        if (b.sessions.some(s => s.status === "initiated" || s.status === "uploading")) throw new UploadFailure("conflict");
        b.status = "processing"; batches.set(c.batchId, b); result = b; break;
      }
      case "createSession":
        if (!open) throw new UploadFailure("conflict");
        if (!sessions.has(c.uploadId) && getBatch(c.batchId).status !== "uploading") throw new UploadFailure("conflict");
        if (!sessions.has(c.uploadId)) sessions.set(c.uploadId, { id: c.uploadId, uploadBatchId: c.batchId, status: "initiated", expiresAt: new Date((options.now?.() ?? Date.now()) + 86400_000).toISOString(), completedAt: null, partSizeBytes: PART_BYTES, maxFileSizeBytes: MAX_FILE_BYTES, validationStatus: null, validationErrorCode: null });
        result = sessions.get(c.uploadId); break;
      case "session": {
        const s = sessions.get(c.uploadId); if (!s) throw new UploadFailure("permission");
        if (Date.parse(s.expiresAt) <= (options.now?.() ?? Date.now()) && s.status !== "completed" && s.status !== "aborted") s.status = "expired";
        result = s; break;
      }
      case "signPart":
        if (!open) throw new UploadFailure("conflict");
        result = { partNumber: c.partNumber, url: `https://storage.example.invalid/part-${c.partNumber}?temporary=capability`, expiresIn: 900 }; break;
      case "completeUpload": {
        if (!open) throw new UploadFailure("conflict");
        const s = sessions.get(c.uploadId)!; s.status = "completed"; s.validationStatus = "pending"; s.completedAt = new Date().toISOString(); result = s; break;
      }
      case "abortUpload": { const s = sessions.get(c.uploadId); if (!s) throw new UploadFailure("permission"); if (s.status === "completed") throw new UploadFailure("conflict"); s.status = "aborted"; result = s; break; }
    }
    return snapshot(result) as T;
  };
  const put: PutPart = async (url, blob, signal, progress, checksumSha256) => {
    puts.push({ url, blob, checksumSha256 });
    if (options.put) return options.put(url, blob, signal, progress, checksumSha256);
    signal.throwIfAborted(); progress(blob.size); return ETAG_VALUE;
  };
  const store = new UploadPlanStore(storage, OWNER, ORG, EVENT);
  const engine = new UploadEngine({ api, put, store, windowOpen: open, busyRetryDelaysMs: options.busyRetryDelaysMs ?? [] });
  return { engine, api, put, store, storage, commands, sessions, batches, puts, getBatch, setOpen: (v: boolean) => { open = v; } };
}
export async function until(predicate: () => boolean) {
  for (let i = 0; i < 500; i++) { if (predicate()) return; await new Promise(resolve => setTimeout(resolve, 1)); }
  throw new Error("Synthetic operation did not reach its checkpoint");
}
