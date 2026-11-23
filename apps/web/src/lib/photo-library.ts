import { FormError } from "./forms.ts";
import { parseUuid } from "./ids.ts";

/** API shapes (P3-011/012/013/017). Metadata only: no object keys, filenames or participant data. */
export const PUBLICATION_STATUSES = ["hidden", "review", "published"] as const;
export type PublicationStatus = (typeof PUBLICATION_STATUSES)[number];

export interface LibraryPhoto {
  id: string;
  uploadBatchId: string;
  publicationStatus: PublicationStatus;
  processingStatus: "pending" | "running" | "completed" | "failed";
  checksumSha256: string;
  byteSize: number;
  mimeType: string;
  widthPx: number;
  heightPx: number;
  capturedAt: string | null;
  uploadedAt: string;
  publishedAt: string | null;
  photographerMembershipId: string;
  photographerName: string | null;
}

export interface LibraryPage {
  items: LibraryPhoto[];
  nextCursor: string | null;
}

export interface PreviewUrl {
  photoId: string;
  variantKind: "thumbnail" | "watermarked_preview";
  url: string;
  expiresAt: string;
  widthPx: number;
  heightPx: number;
}

export interface PipelineProgress {
  uploadAttemptCount: number;
  uploadedCount: number;
  acceptedPhotoCount: number;
  uploadingCount: number;
  validationPendingCount: number;
  rejectedCount: number;
  duplicateCount: number;
  validationFailedCount: number;
  abandonedCount: number;
  processingCount: number;
  processingFailedCount: number;
  publishedCount: number;
  failedCount: number;
}

export type MatchDecision = "candidate" | "approved" | "rejected";

export interface ReviewMatch {
  id: string;
  photoId: string;
  registrationId: string;
  sourceKind: "bib" | "face" | "manual";
  detectedBibId: string | null;
  decision: MatchDecision;
  isActive: boolean;
  outdated: boolean;
  revalidationRequired: boolean;
  currentEligibility: boolean;
  reviewedAt: string | null;
  reviewToken: string;
}

export interface MatchPage {
  items: ReviewMatch[];
  nextCursor: string | null;
}

export function publicationFilter(value: unknown): PublicationStatus | null {
  return typeof value === "string" && (PUBLICATION_STATUSES as readonly string[]).includes(value)
    ? (value as PublicationStatus)
    : null;
}

/** Query strings are untrusted: only an allowlisted filter and a canonical UUID cursor pass. */
export function libraryPath(eventId: string, filter: PublicationStatus | null, after: string | null): string {
  const query = new URLSearchParams({ limit: "24" });
  if (filter) query.set("publicationStatus", filter);
  if (after) query.set("after", after);
  return `/v1/organizer/events/${eventId}/photos?${query}`;
}

export function matchesPath(eventId: string, cursor: string | null): string {
  const query = new URLSearchParams({ limit: "50" });
  if (cursor) query.set("cursor", cursor);
  return `/v1/organizer/events/${eventId}/matches?${query}`;
}

export function thumbnailPath(eventId: string, photoId: string): string {
  return `/v1/organizer/events/${eventId}/photos/${photoId}/variants/thumbnail/url`;
}

/** Signed preview URLs must be https and carry no credentials before they reach an <img>. */
export function safeImageUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.toString() : null;
  } catch {
    return null;
  }
}

export const MAX_PUBLICATION_PHOTOS = 100;

export function parsePublicationForm(form: FormData): { status: PublicationStatus; photoIds: string[] } {
  const status = publicationFilter(form.get("publicationStatus"));
  if (!status) throw new FormError("publicationStatus is invalid");
  const ids = new Set<string>();
  for (const raw of form.getAll("photoId")) {
    const id = parseUuid(raw);
    if (!id) throw new FormError("photoId is invalid");
    ids.add(id);
  }
  if (ids.size === 0) throw new FormError("select at least one photo");
  if (ids.size > MAX_PUBLICATION_PHOTOS) throw new FormError("too many photos");
  return { status, photoIds: [...ids] };
}

const REVIEW_ACTIONS = ["approve", "reject", "reset"] as const;
const DECISIONS = ["candidate", "approved", "rejected"] as const;
const TOKEN = /^[a-f0-9]{64}$/;
// Mirrors the API reason rule: printable text, no control characters.
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

export function reason(form: FormData): string {
  const value = form.get("reason");
  const trimmed = typeof value === "string" ? value.trim() : "";
  if (!trimmed || trimmed.length > 500 || CONTROL.test(trimmed)) throw new FormError("reason is invalid");
  return trimmed;
}

export function parseReviewForm(form: FormData): {
  action: (typeof REVIEW_ACTIONS)[number];
  matchId: string;
  body: { expectedDecision: MatchDecision; reviewToken: string; reason: string };
} {
  const action = form.get("action");
  if (typeof action !== "string" || !(REVIEW_ACTIONS as readonly string[]).includes(action)) {
    throw new FormError("action is invalid");
  }
  const matchId = parseUuid(form.get("matchId"));
  if (!matchId) throw new FormError("matchId is invalid");
  const expected = form.get("expectedDecision");
  if (typeof expected !== "string" || !(DECISIONS as readonly string[]).includes(expected)) {
    throw new FormError("expectedDecision is invalid");
  }
  const token = form.get("reviewToken");
  if (typeof token !== "string" || !TOKEN.test(token)) throw new FormError("reviewToken is invalid");
  return {
    action: action as (typeof REVIEW_ACTIONS)[number],
    matchId,
    body: { expectedDecision: expected as MatchDecision, reviewToken: token, reason: reason(form) },
  };
}

export function sourceLabel(kind: string): string {
  return kind === "bib" ? "Bib" : kind === "manual" ? "Manual" : kind === "face" ? "Face" : "Other";
}

export function decisionLabel(decision: string): string {
  return decision === "approved" ? "Approved" : decision === "rejected" ? "Rejected" : "Candidate";
}

export function publicationLabel(status: string): string {
  return status === "published" ? "Published" : status === "review" ? "In review" : "Hidden";
}

export function processingLabel(status: string): string {
  return (
    { pending: "Pending", running: "Processing", completed: "Processed", failed: "Failed" } as Record<string, string>
  )[status] ?? "Unknown";
}

export function allowanceLabel(warning: string | null | undefined): string | null {
  switch (warning) {
    case "warning":
      return "Photo usage is at 80% or more of the included allowance.";
    case "notice":
      return "Photo usage has reached the included allowance.";
    case "exceeded":
      return "Photo usage exceeds the included allowance; extra photos are charged per the fee contract.";
    default:
      return null;
  }
}

export interface BibDetection {
  id: string;
  photoId: string;
  bibCandidate: string;
  correctedBibNumber: string | null;
  correctionToken: string;
}

// Mirrors the roster bib rule (apps/api roster.BIB); leading zeros are significant.
const BIB = /^[A-Za-z0-9][A-Za-z0-9-]{0,31}$/;

export function parseCorrectionForm(form: FormData): {
  detectedBibId: string;
  body: {
    correctedBibNumber: string;
    expectedCorrectedBibNumber: string | null;
    correctionToken: string;
    reason: string;
  };
} {
  const detectedBibId = parseUuid(form.get("detectedBibId"));
  if (!detectedBibId) throw new FormError("detectedBibId is invalid");
  const corrected = form.get("correctedBibNumber");
  const value = typeof corrected === "string" ? corrected.trim() : "";
  if (!BIB.test(value)) throw new FormError("correctedBibNumber is invalid");
  const previous = form.get("expectedCorrectedBibNumber");
  const expected = typeof previous === "string" && previous !== "" ? previous : null;
  if (expected !== null && !BIB.test(expected)) throw new FormError("expectedCorrectedBibNumber is invalid");
  const token = form.get("correctionToken");
  if (typeof token !== "string" || !TOKEN.test(token)) throw new FormError("correctionToken is invalid");
  return {
    detectedBibId,
    body: { correctedBibNumber: value, expectedCorrectedBibNumber: expected, correctionToken: token, reason: reason(form) },
  };
}

export function registrationByBibPath(eventId: string, bib: string): string {
  return `/v1/organizer/events/${eventId}/registrations?${new URLSearchParams({ bibNumber: bib })}`;
}
