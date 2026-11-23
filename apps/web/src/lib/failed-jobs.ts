import { FormError } from "./forms.ts";
import { parseUuid } from "./ids.ts";

/** Response shapes from GET /v1/admin/failed-jobs (P3-014). No keys, filenames or participant data. */
export const FAILED_JOB_CATEGORIES = [
  "processing",
  "validation",
  "duplicate_cleanup",
  "publication",
  "bib_rematch",
  "upload_cleanup",
] as const;
export type FailedJobCategory = (typeof FAILED_JOB_CATEGORIES)[number];

export interface AdminFailedJob {
  jobId: string;
  organizationId: string;
  eventId: string;
  category: FailedJobCategory;
  jobKind: string;
  status: "failed" | "dead_letter";
  processingVersion: number | null;
  attemptCount: number | null;
  maxAttempts: number | null;
  errorCode: string | null;
  recordedAt: string;
  finishedAt: string | null;
  retryable: boolean;
  retryReason: "unsupported_recovery" | "cleanup_eligibility_required" | "eligible_cleanup";
}

export interface AdminFailedJobList {
  items: AdminFailedJob[];
  nextCursor: string | null;
}

export interface AdminJobRetryView {
  jobId: string;
  category: "upload_cleanup";
  status: "pending";
  attemptCount: number;
  transitioned: boolean;
  delivery: "durable_cleanup_intent";
}

const CATEGORY_LABELS: Record<FailedJobCategory, string> = {
  processing: "Processing",
  validation: "Validation",
  duplicate_cleanup: "Duplicate cleanup",
  publication: "Publication",
  bib_rematch: "Bib rematch",
  upload_cleanup: "Upload cleanup",
};

/** Fixed labels; unknown codes are shown as a generic label, never echoed. */
const ERROR_LABELS: Record<string, string> = {
  processing_failed: "Processing failed",
  bib_rematch_blocked: "Bib rematch blocked",
  processor_unavailable: "Processor unavailable",
  biometrics_disabled: "Biometrics disabled",
  retries_exhausted: "Retries exhausted",
  transport_exhausted: "Queue delivery exhausted",
  invalid_image: "Invalid image",
  unsupported_format: "Unsupported format",
  image_too_large: "Image too large",
  authority_revoked: "Uploader authority revoked",
  missing_original: "Original missing",
  object_changed: "Original changed",
  duplicate: "Duplicate",
  cleanup_failed: "Cleanup failed",
  accepted_original_protected: "Accepted original protected",
  queue_unavailable: "Queue unavailable",
  provider_unavailable: "Storage provider unavailable",
};

const RETRY_REASON_LABELS: Record<AdminFailedJob["retryReason"], string> = {
  eligible_cleanup: "Retry available",
  cleanup_eligibility_required: "Not eligible for retry",
  unsupported_recovery: "No safe retry for this job type",
};

export function categoryLabel(category: string): string {
  return Object.hasOwn(CATEGORY_LABELS, category)
    ? CATEGORY_LABELS[category as FailedJobCategory]
    : "Other";
}

export function errorLabel(code: string | null): string {
  if (code === null) return "None recorded";
  return Object.hasOwn(ERROR_LABELS, code) ? ERROR_LABELS[code]! : "Other error";
}

export function retryReasonLabel(reason: string): string {
  return Object.hasOwn(RETRY_REASON_LABELS, reason)
    ? RETRY_REASON_LABELS[reason as AdminFailedJob["retryReason"]]
    : "Not eligible for retry";
}

const CURSOR = new RegExp(
  `^(${FAILED_JOB_CATEGORIES.join("|")}):[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`,
);

/** Mirrors the API cursor pattern so a crafted query string is dropped, not forwarded. */
export function parseCursor(value: unknown): string | null {
  return typeof value === "string" && value.length <= 64 && CURSOR.test(value) ? value : null;
}

export function failedJobsPath(cursor: string | null): string {
  const query = cursor ? `?${new URLSearchParams({ limit: "50", cursor })}` : "?limit=50";
  return `/v1/admin/failed-jobs${query}`;
}

/**
 * Parses the retry form. Only upload-cleanup jobs have a safe retry (P3-014); the
 * explicit confirmation checkbox is required so a stray click cannot reset a job.
 */
export function parseRetryForm(form: FormData): { category: "upload_cleanup"; jobId: string } {
  if (form.get("category") !== "upload_cleanup") throw new FormError("category is invalid");
  const jobId = parseUuid(form.get("jobId"));
  if (!jobId) throw new FormError("jobId is invalid");
  if (form.get("confirm") !== "yes") throw new FormError("confirmation is required");
  return { category: "upload_cleanup", jobId };
}

export function retryPath(job: { category: "upload_cleanup"; jobId: string }): string {
  return `/v1/admin/failed-jobs/${job.category}/${job.jobId}/retry`;
}
