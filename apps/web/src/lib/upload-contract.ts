/** P3-006/007/010/024, OpenAPI v0.14. No provider handles or application credentials. */
export const PART_BYTES = 10 * 1024 * 1024;
export const MAX_FILE_BYTES = 5 * PART_BYTES;
export const MAX_FILES = 2000;
export const UPLOAD_CONCURRENCY = 3;
/**
 * Upload API calls in flight at once. The API admits two upload requests per organization
 * and answers 503 at once beyond that, so the browser never sends more than two; storage
 * PUTs (UPLOAD_CONCURRENCY files) do not count against it.
 */
export const API_CONCURRENCY = 2;
/** Backoff before retrying a 503 "unavailable" upload API call; the commands are replay-safe. */
export const BUSY_RETRY_DELAYS_MS: readonly number[] = [500, 1000, 2000, 4000];
export const ETAG = /^(?:[0-9a-fA-F]{32}|"[0-9a-fA-F]{32}")$/;
/** Canonical base64 SHA-256, as S3's x-amz-checksum-sha256 header (P3-024). */
export const SHA256_BASE64 = /^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$/;
export function hexToBase64(hex: string): string {
  if (!/^[a-f0-9]{64}$/.test(hex)) throw new UploadFailure("invalid");
  return btoa(String.fromCharCode(...hex.match(/../g)!.map(b => parseInt(b, 16))));
}
export const VALIDATION_CODES = ["invalid_image", "unsupported_format", "image_too_large", "authority_revoked", "missing_original", "object_changed", "duplicate", "processing_failed", "retries_exhausted", "transport_exhausted"] as const;
export type ValidationCode = typeof VALIDATION_CODES[number];
export interface CompletedPart { partNumber: number; etag: string }
export interface VerifiedPart extends CompletedPart { checksumSha256: string }
export interface UploadWindow { eventId: string; isOpen: boolean }
export interface UploadSession {
  id: string;
  uploadBatchId: string;
  status: "initiated" | "uploading" | "completed" | "aborted" | "expired";
  expiresAt: string;
  completedAt: string | null;
  partSizeBytes: number;
  maxFileSizeBytes: number;
  validationStatus: "pending" | "accepted" | "rejected" | "duplicate" | "failed" | null;
  validationErrorCode: ValidationCode | null;
}
export interface UploadBatch {
  id: string;
  eventId: string;
  status: "uploading" | "processing" | "completed" | "failed";
  originalCount: number;
  validationPendingCount: number;
  rejectedCount: number;
  duplicateCount: number;
  validationFailedCount: number;
  sessions: UploadSession[];
}
export interface SignedPart { partNumber: number; url: string; expiresIn: number }
export type UploadCommand =
  | { operation: "window" }
  | { operation: "createBatch"; batchId: string }
  | { operation: "batch"; batchId: string }
  | { operation: "completeBatch"; batchId: string }
  | { operation: "createSession"; batchId: string; uploadId: string; sourceFilename: string }
  | { operation: "session"; uploadId: string }
  | { operation: "abortUpload"; uploadId: string }
  | { operation: "signPart"; uploadId: string; partNumber: number; contentLength: number; checksumSha256: string }
  | { operation: "completeUpload"; uploadId: string; parts: VerifiedPart[] };

export type UploadErrorCode = "authentication" | "permission" | "unavailable" | "conflict" | "invalid" | "storage" | "etag" | "mismatch" | "capacity" | "persistence";
export class UploadFailure extends Error {
  readonly code: UploadErrorCode;
  constructor(code: UploadErrorCode) { super(uploadMessage(code)); this.code = code; }
}
export function uploadMessage(code: UploadErrorCode): string {
  return {
    authentication: "Your session has ended. Sign in again, then return to this event.",
    permission: "This event or batch is no longer available to you. Your role or event assignment may have changed.",
    unavailable: "The upload service is unavailable. Pause and try again later.",
    conflict: "The upload window may have closed, or this session or batch has changed. Refresh results before retrying.",
    invalid: "The upload request could not be verified. Refresh the page.",
    storage: "The storage transfer was interrupted or its URL expired. Retry to request a fresh URL.",
    etag: "Storage did not return a readable, valid ETag. Check browser CORS integration before retrying.",
    mismatch: "This file does not match the saved upload. Reselect the exact original file.",
    capacity: "A batch supports 2,000 sessions, including cancelled and expired sessions. Start a new batch when this one is sealed.",
    persistence: "Recovery metadata could not be saved. Uploading is paused; allow browser storage and retry.",
  }[code];
}
export function validationMessage(code: ValidationCode | null): string {
  if (!code) return "";
  return {
    invalid_image: "The image could not be decoded as a valid JPEG.",
    unsupported_format: "The original is not a supported JPEG.",
    image_too_large: "The image exceeds the permitted size or dimensions.",
    authority_revoked: "Photographer upload authority was withdrawn.",
    missing_original: "The uploaded original is unavailable.",
    object_changed: "The stored original changed during validation.",
    duplicate: "This image already exists in this event; no new original was accepted.",
    processing_failed: "Validation could not finish.",
    retries_exhausted: "Validation exhausted its retry allowance.",
    transport_exhausted: "Validation delivery exhausted its retry allowance.",
  }[code];
}
export function fileProblem(file: Pick<File, "name" | "size" | "type">): string | null {
  if (!file.size) return "Empty files cannot be uploaded.";
  if (file.size > MAX_FILE_BYTES) return "This file exceeds 50 MiB.";
  // MPO (multi-picture JPEG) originals are accepted as their primary image (P3-026,
  // P4-007); browsers report them as image/jpeg, image/mpo or no type. The worker checks the bytes.
  if (!/\.(jpe?g|mpo)$/i.test(file.name) || !["", "image/jpeg", "image/mpo"].includes(file.type)) return "Choose JPEG or MPO originals (.jpg, .jpeg or .mpo).";
  if (!file.name || file.name.length > 255 || /[\x00-\x1f\x7f/\\]/.test(file.name)) return "Use a filename of 1–255 characters without path separators or control characters.";
  return null;
}
export function partRanges(size: number): { partNumber: number; start: number; end: number }[] {
  if (!Number.isSafeInteger(size) || size <= 0 || size > MAX_FILE_BYTES) throw new UploadFailure("invalid");
  return Array.from({ length: Math.ceil(size / PART_BYTES) }, (_, index) => ({ partNumber: index + 1, start: index * PART_BYTES, end: Math.min(size, (index + 1) * PART_BYTES) }));
}
