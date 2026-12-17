import { ApiError, type ApiClient } from "./api-client.ts";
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
  /** The runner can see and buy the photo now. */
  currentEligibility: boolean;
  /** P4-013: a current candidate shown to the runner without staff review (face, or a bib on the runner). */
  shownWithoutReview: boolean;
  /** P4-013: rejected by the runner ("This isn't me"); other unreviewed rejections are automatic. */
  hiddenByRunner: boolean;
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

/** API paths exclude query strings; callers pass validated queries separately to get(). */
export function libraryPath(eventId: string): string {
  return `/v1/organizer/events/${eventId}/photos`;
}

export function matchesPath(eventId: string): string {
  return `/v1/organizer/events/${eventId}/matches`;
}

/**
 * The API keeps whole-photo processingStatus at "pending" after previews and OCR
 * finish (per-job state lives in processing jobs), and its thumbnail route itself
 * requires a completed preview job, answering 404 otherwise. So request a thumbnail
 * for every photo that has not failed and let the API decide.
 */
export function shouldRequestThumbnail(photo: Pick<LibraryPhoto, "processingStatus">): boolean {
  return photo.processingStatus !== "failed";
}

/** P6-014: the most photo ids one thumbnail batch request may carry (the API refuses more). */
export const THUMBNAIL_BATCH_LIMIT = 48;

export interface PreviewUrlList {
  items: PreviewUrl[];
}

/** P6-014: POST {photoIds} here for up to THUMBNAIL_BATCH_LIMIT signed thumbnail URLs at once. */
export function thumbnailUrlsPath(eventId: string): string {
  return `/v1/organizer/events/${eventId}/photos/thumbnail-urls`;
}

export type PreviewVariant = PreviewUrl["variantKind"];

/** Only the two staff preview variants exist; anything else (including originals) is refused. */
export function previewVariant(value: unknown): PreviewVariant | null {
  return value === "thumbnail" || value === "watermarked_preview" ? value : null;
}

export function variantUrlPath(eventId: string, photoId: string, variant: PreviewVariant): string {
  return `/v1/organizer/events/${eventId}/photos/${photoId}/variants/${variant}/url`;
}

/** Same-origin dashboard link that mints a fresh signed preview URL when clicked. */
export function reviewPhotoHref(orgId: string, eventId: string, photoId: string, variant: PreviewVariant): string {
  return `/dashboard/o/${orgId}/events/${eventId}/review/photo/${photoId}/${variant}`;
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

/**
 * Organizer photo deletion (P3-021): irreversible, so the form must carry an explicit
 * confirmation. At most MAX_PUBLICATION_PHOTOS ids per atomic API request.
 */
export function parseDeletionForm(form: FormData): { photoIds: string[] } {
  if (form.get("confirmDelete") !== "yes") throw new FormError("confirm that deletion is permanent");
  const ids = new Set<string>();
  for (const raw of form.getAll("photoId")) {
    const id = parseUuid(raw);
    if (!id) throw new FormError("photoId is invalid");
    ids.add(id);
  }
  if (ids.size === 0) throw new FormError("select at least one photo");
  if (ids.size > MAX_PUBLICATION_PHOTOS) throw new FormError("too many photos");
  return { photoIds: [...ids] };
}

export function photoDeletionPath(eventId: string): string {
  return `/v1/organizer/events/${eventId}/photos/deletions`;
}

/** Typed confirmation for deleting every photo in an event. */
export const DELETE_ALL_PHRASE = "DELETE ALL";

export function parseDeleteAllForm(form: FormData): void {
  if (String(form.get("confirmDeleteAll") ?? "").trim() !== DELETE_ALL_PHRASE) {
    throw new FormError(`type ${DELETE_ALL_PHRASE} to delete every photo`);
  }
}

/**
 * Deletes every photo in the event, 100 per atomic API request. Deleted photos drop out of
 * the library, so each round re-reads the first page. Bounded by rounds and a time budget so
 * one request stays well inside the hosting timeout; `remaining` tells the caller to repeat.
 */
export async function deleteAllPhotos(
  client: Pick<ApiClient, "get" | "send">,
  eventId: string,
  { maxRounds = 10, budgetMs = 12_000, now = () => Date.now() } = {},
): Promise<{ deleted: number; remaining: boolean }> {
  const retry = busyRetrier();
  const started = now();
  // Checked before every API call, not only per round, so one request stays inside the
  // hosting timeout; stopping early only means "more remain" and the user runs it again.
  const inBudget = () => now() - started < budgetMs;
  let deleted = 0;
  for (let round = 0; round < maxRounds && inBudget(); round++) {
    const page = await retry(() => client.get<LibraryPage>(libraryPath(eventId), { limit: MAX_PUBLICATION_PHOTOS }));
    if (page.items.length === 0) return { deleted, remaining: false };
    if (!inBudget()) return { deleted, remaining: true };
    const photoIds = page.items.map((photo) => photo.id);
    await retry(() => client.send("POST", photoDeletionPath(eventId), { body: { photoIds } }));
    deleted += photoIds.length;
  }
  if (!inBudget()) return { deleted, remaining: true };
  const rest = await retry(() => client.get<LibraryPage>(libraryPath(eventId), { limit: 1 }));
  return { deleted, remaining: rest.items.length > 0 };
}

const REVIEW_ACTIONS = ["approve", "reject", "reset"] as const;
const DECISIONS = ["candidate", "approved", "rejected"] as const;
const TOKEN = /^[a-f0-9]{64}$/;
// Mirrors the API reason rule: printable text, no control characters.
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

/**
 * The API records a reason with every review decision (match history and audit). Reviewers
 * may leave it blank; the dashboard then records a standard reason naming the action.
 */
export function reason(form: FormData, fallback?: string): string {
  const value = form.get("reason");
  const trimmed = typeof value === "string" ? value.trim() : "";
  if (!trimmed && fallback) return fallback;
  if (!trimmed || trimmed.length > 500 || CONTROL.test(trimmed)) throw new FormError("reason is invalid");
  return trimmed;
}

const DEFAULT_REVIEW_REASON = {
  approve: "Approved in match review",
  reject: "Rejected in match review",
  reset: "Reset to candidate in match review",
} as const;

export const DEFAULT_CORRECTION_REASON = "Bib corrected in match review";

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
    body: {
      expectedDecision: expected as MatchDecision,
      reviewToken: token,
      reason: reason(form, DEFAULT_REVIEW_REASON[action as (typeof REVIEW_ACTIONS)[number]]),
    },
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
    body: { correctedBibNumber: value, expectedCorrectedBibNumber: expected, correctionToken: token, reason: reason(form, DEFAULT_CORRECTION_REASON) },
  };
}

export function registrationByBibPath(eventId: string): string {
  return `/v1/organizer/events/${eventId}/registrations`;
}

/** Match review lists this many matches per page; each row costs API admission slots. */
export const REVIEW_PAGE_SIZE = 10;

/**
 * Review reads share the organization's two staff admission slots, which answer 503 at once
 * when busy (another tab, a review action, or a previous render still running). A retrier
 * retries such a 503 briefly, but never an unreachable or timed-out API ("api_unreachable"),
 * and all calls sharing one retrier spend at most budgetMs waiting, so a render stays well
 * inside the hosting request timeout. Any other error, or a 503 once the delays or budget
 * run out, is rethrown.
 */
export function busyRetrier(
  budgetMs = 5000,
  delaysMs: readonly number[] = [250, 600, 1200],
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
): <T>(call: () => Promise<T>) => Promise<T> {
  let remaining = budgetMs;
  return async <T>(call: () => Promise<T>): Promise<T> => {
    for (let attempt = 0; ; attempt++) {
      try {
        return await call();
      } catch (error) {
        const busy = error instanceof ApiError && error.status === 503 && error.code !== "api_unreachable";
        const delay = delaysMs[attempt];
        if (!busy || delay === undefined || delay > remaining) throw error;
        remaining -= delay;
        await sleep(delay);
      }
    }
  };
}

/**
 * P6-014: signed thumbnail URLs for a page of photos, THUMBNAIL_BATCH_LIMIT per API request.
 * The batch route holds one staff admission slot per request, where the single-photo route held
 * one per photo, so pages no longer mint thumbnails one at a time. The API leaves out photos
 * whose thumbnail is not ready; a failed request (busy, unreachable or refused) leaves its photos
 * as placeholders. Only https URLs for photos that were asked for are kept. URLs expire two
 * minutes after this render, so pages must load them eagerly (loading="eager" or no loading
 * attribute), never lazily.
 */
export async function thumbnailUrls(
  client: Pick<ApiClient, "send">,
  eventId: string,
  photoIds: Iterable<string>,
  retryBusy: <T>(call: () => Promise<T>) => Promise<T> = busyRetrier(),
): Promise<Map<string, string>> {
  return (await thumbnailBatch(client, eventId, photoIds, retryBusy)).urls;
}

/**
 * P6-026: thumbnailUrls, plus whether any batch request failed (busy, unreachable or refused).
 * A photo the API left out of a successful answer has no thumbnail yet; a failed request means
 * the page cannot tell which of its photos are ready.
 */
export async function thumbnailBatch(
  client: Pick<ApiClient, "send">,
  eventId: string,
  photoIds: Iterable<string>,
  retryBusy: <T>(call: () => Promise<T>) => Promise<T> = busyRetrier(),
): Promise<{ urls: Map<string, string>; failed: boolean }> {
  const wanted = [...new Set([...photoIds].flatMap((id) => parseUuid(id) ?? []))];
  const urls = new Map<string, string>();
  let failed = false;
  for (let start = 0; start < wanted.length; start += THUMBNAIL_BATCH_LIMIT) {
    const batch = wanted.slice(start, start + THUMBNAIL_BATCH_LIMIT);
    const asked = new Set(batch);
    try {
      const list = await retryBusy(() =>
        client.send<PreviewUrlList>("POST", thumbnailUrlsPath(eventId), { body: { photoIds: batch } }),
      );
      for (const item of Array.isArray(list?.items) ? list.items : []) {
        const photoId = parseUuid(item?.photoId);
        const url = safeImageUrl(item?.url);
        if (photoId && url && asked.has(photoId) && item.variantKind === "thumbnail") urls.set(photoId, url);
      }
    } catch {
      // Not available right now: these photos show placeholders; the API remains the authority.
      failed = true;
    }
  }
  return { urls, failed };
}

/** A review bib search term, exactly as the roster stores bibs (leading zeros kept), or null. */
export function parseBibSearch(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return BIB.test(trimmed) ? trimmed : null;
}
