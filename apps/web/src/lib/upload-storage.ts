import { parseUuid } from "./ids.ts";
import { ETAG, MAX_FILES, MAX_FILE_BYTES, partRanges, UploadFailure, type CompletedPart } from "./upload-contract.ts";

export interface FilePlan {
  id: string; name: string; size: number; lastModified: number;
  /** SHA-256 for every original 10 MiB slice, in order. Never the original bytes. */
  hashes: string[];
  parts: CompletedPart[];
  sessionAttempted: boolean;
  expiresAt: string | null;
  cancelRequested: boolean;
}
export interface UploadPlan { version: 1; orgId: string; eventId: string; batchId: string; files: FilePlan[] }
export type PlanStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;
export const PREVIOUS_BATCH_LIMIT = 5;
export const PREVIOUS_BATCH_TTL_MS = 7 * 24 * 60 * 60 * 1000;
export interface PreviousBatchReference { batchId: string; archivedAt: number }
const uuid4 = (v: unknown): v is string => typeof v === "string" && parseUuid(v) === v && v[14] === "4" && /[89ab]/.test(v[19] ?? "");

const OWNER_SCOPE = /^[0-9a-f]{64}$/;

/** Per-file records keep each progress checkpoint O(1); the manifest changes on selection. */
export class UploadPlanStore {
  readonly storage: PlanStorage;
  readonly owner: string;
  readonly orgId: string;
  readonly eventId: string;
  readonly key: string;
  readonly now: () => number;
  /** `owner` is the server-derived uploadOwnerScope, so users sharing a browser never see each other's plans. */
  constructor(storage: PlanStorage, owner: string, orgId: string, eventId: string, now: () => number = Date.now) {
    if (!OWNER_SCOPE.test(owner) || !parseUuid(orgId) || !parseUuid(eventId)) throw new UploadFailure("invalid");
    this.storage = storage; this.owner = owner; this.orgId = orgId; this.eventId = eventId;
    this.key = `mp-upload-v1:${owner}:${orgId}:${eventId}`;
    this.now = now;
  }
  saveFile(batchId: string, file: FilePlan): void {
    // Deliberately project: File, URLs, response objects and credentials cannot be saved.
    const { id, name, size, lastModified, hashes, parts, sessionAttempted, expiresAt, cancelRequested } = file;
    try { this.storage.setItem(`${this.key}:${batchId}:${id}`, JSON.stringify({ id, name, size, lastModified, hashes, parts, sessionAttempted, expiresAt, cancelRequested })); }
    catch { throw new UploadFailure("persistence"); }
  }
  save(plan: UploadPlan): void {
    for (const file of plan.files) this.saveFile(plan.batchId, file);
    try { this.storage.setItem(this.key, JSON.stringify({ version: 1, orgId: this.orgId, eventId: this.eventId, batchId: plan.batchId, ids: plan.files.map(f => f.id) })); }
    catch { throw new UploadFailure("persistence"); }
  }
  read(): UploadPlan | null {
    try {
      const raw = this.storage.getItem(this.key);
      if (!raw) return null;
      if (raw.length > 100_000) throw new Error();
      const m = JSON.parse(raw);
      if (m.version !== 1 || m.orgId !== this.orgId || m.eventId !== this.eventId || !uuid4(m.batchId) || !Array.isArray(m.ids) || m.ids.length > MAX_FILES || new Set(m.ids).size !== m.ids.length) throw new Error();
      const files: FilePlan[] = m.ids.map((id: unknown) => {
        if (!uuid4(id)) throw new Error();
        const row = this.storage.getItem(`${this.key}:${m.batchId}:${id}`);
        if (!row || row.length > 4096) throw new Error();
        const f = JSON.parse(row);
        if (f.id !== id || typeof f.name !== "string" || !f.name || f.name.length > 255 || /[\x00-\x1f\x7f/\\]/.test(f.name) || !Number.isSafeInteger(f.size) || f.size <= 0 || f.size > MAX_FILE_BYTES || !Number.isSafeInteger(f.lastModified) || f.lastModified < 0 || !Array.isArray(f.hashes) || f.hashes.length !== partRanges(f.size).length || !f.hashes.every((h: unknown) => typeof h === "string" && /^[a-f0-9]{64}$/.test(h)) || typeof f.sessionAttempted !== "boolean" || typeof f.cancelRequested !== "boolean" || !(f.expiresAt === null || (typeof f.expiresAt === "string" && Number.isFinite(Date.parse(f.expiresAt)))) || !Array.isArray(f.parts)) throw new Error();
        let previous = 0;
        for (const p of f.parts) {
          if (!Number.isInteger(p.partNumber) || p.partNumber <= previous || p.partNumber > f.hashes.length || typeof p.etag !== "string" || !ETAG.test(p.etag)) throw new Error();
          previous = p.partNumber;
        }
        // Ignore unknown saved fields; they never become engine state or authority.
        return { id, name: f.name, size: f.size, lastModified: f.lastModified, hashes: f.hashes, parts: f.parts.map((p: CompletedPart) => ({ partNumber: p.partNumber, etag: p.etag })), sessionAttempted: f.sessionAttempted, expiresAt: f.expiresAt, cancelRequested: f.cancelRequested };
      });
      return { version: 1, orgId: this.orgId, eventId: this.eventId, batchId: m.batchId, files };
    } catch { throw new UploadFailure("persistence"); }
  }
  clear(plan: UploadPlan): void {
    try {
      for (const f of plan.files) this.storage.removeItem(`${this.key}:${plan.batchId}:${f.id}`);
      this.storage.removeItem(this.key);
    } catch { throw new UploadFailure("persistence"); }
  }
  /** References only: no filenames, validation snapshots, credentials or originals.
   * Retention is five batches per org/event, seven days from first archival.
   * Expiry/eviction is local only and never changes server records or authority.
   */
  previousBatches(): PreviousBatchReference[] {
    try {
      const raw = this.storage.getItem(`${this.key}:history-v1`);
      if (!raw) return [];
      if (raw.length > 2048) throw new Error();
      const value = JSON.parse(raw);
      if (value.version !== 1 || value.orgId !== this.orgId || value.eventId !== this.eventId || !Array.isArray(value.items) || value.items.length > PREVIOUS_BATCH_LIMIT) throw new Error();
      const seen = new Set<string>();
      const items: PreviousBatchReference[] = [];
      for (const item of value.items) {
        if (!item || !uuid4(item.batchId) || !Number.isSafeInteger(item.archivedAt) || item.archivedAt < 0 || item.archivedAt > this.now() || seen.has(item.batchId)) throw new Error();
        seen.add(item.batchId);
        if (this.now() - item.archivedAt < PREVIOUS_BATCH_TTL_MS) items.push({ batchId: item.batchId, archivedAt: item.archivedAt });
      }
      if (items.length !== value.items.length) this.writePreviousBatches(items);
      return items;
    } catch { throw new UploadFailure("persistence"); }
  }
  rememberBatch(batchId: string): void {
    if (!uuid4(batchId)) throw new UploadFailure("invalid");
    const items = this.previousBatches();
    // A refresh or repeated archival does not extend the original expiry.
    if (!items.some(item => item.batchId === batchId)) items.unshift({ batchId, archivedAt: this.now() });
    this.writePreviousBatches(items.slice(0, PREVIOUS_BATCH_LIMIT));
  }
  private writePreviousBatches(items: PreviousBatchReference[]): void {
    try { this.storage.setItem(`${this.key}:history-v1`, JSON.stringify({ version: 1, orgId: this.orgId, eventId: this.eventId, items: items.map(({ batchId, archivedAt }) => ({ batchId, archivedAt })) })); }
    catch { throw new UploadFailure("persistence"); }
  }
}

/** Sequential slices bound hashing memory to one 10 MiB buffer per selection. */
export async function fingerprint(file: Blob, signal?: AbortSignal): Promise<string[]> {
  const hashes: string[] = [];
  for (const range of partRanges(file.size)) {
    signal?.throwIfAborted();
    const bytes = await file.slice(range.start, range.end).arrayBuffer();
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    signal?.throwIfAborted();
    hashes.push(Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join(""));
  }
  return hashes;
}

/** Key prefix shared by every upload plan, file record and batch-history entry. */
export const UPLOAD_STORAGE_PREFIX = "mp-upload-v1:";

/**
 * Removes every saved upload plan from this browser. Called on sign-out so a later
 * user of a shared device cannot read another photographer's filenames, slice hashes
 * or batch IDs. Server data stays protected either way; this is local privacy only.
 */
export function clearUploadPlans(storage: Pick<Storage, "length" | "key" | "removeItem">): void {
  const keys: string[] = [];
  for (let i = 0; i < storage.length; i++) {
    const key = storage.key(i);
    if (key?.startsWith(UPLOAD_STORAGE_PREFIX)) keys.push(key);
  }
  for (const key of keys) storage.removeItem(key);
}
