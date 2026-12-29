/**
 * P4-003 participant face consent, selfie enrollment and face search client.
 *
 * Calls the API with the participant's own session cookie, from the server only. Nothing
 * here sends or receives a face id or similarity value; the selfie bytes go straight to
 * the API, which normalises them in memory and never stores them.
 */

import { parseUuidValue } from "./orders.ts";

export type FetchLike = (url: string, init: RequestInit) => Promise<Response>;
export type ConsentKind = "face_enrollment" | "face_search";
export type ConsentAction = "granted" | "withdrawn";

export interface ConsentState {
  consentKind: ConsentKind;
  action: ConsentAction | null;
  policyVersion: string | null;
  recordedAt: string | null;
}

export interface ConsentsView {
  currentPolicyVersion: string;
  faceSearchAvailable: boolean;
  consents: ConsentState[];
}

export type EnrollmentStatus = "none" | "pending" | "active" | "revoked" | "deletion_pending" | "deleted";

export interface SearchView {
  searchId: string;
  status: "authorized" | "processing" | "completed" | "rejected" | "failed";
  matchCount: number | null;
  photoIds?: string[] | null;
}

export const REASONS = [
  "face_search_unavailable",
  "consent_required",
  "policy_version_mismatch",
  "already_enrolled",
  "enrollment_required",
  "selfie_face_required",
  "rate_limited",
  "search_rejected",
  "provider_unavailable",
] as const;
export type Reason = (typeof REASONS)[number];

export function isReason(value: unknown): value is Reason {
  return typeof value === "string" && (REASONS as readonly string[]).includes(value);
}

export class FaceApiError extends Error {
  readonly status: number;
  readonly reason: Reason | null;

  constructor(status: number, reason: Reason | null) {
    super(`Face request failed (${status})`);
    this.status = status;
    this.reason = reason;
  }
}

export const MAX_SELFIE_BYTES = 4 * 1024 * 1024;
export const SELFIE_TYPES = ["image/jpeg", "image/png"] as const;

export interface FaceClientOptions {
  baseUrl: string;
  token: string;
  origin: string;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
}

export interface FaceClient {
  consents(): Promise<ConsentsView>;
  setConsent(kind: ConsentKind, action: ConsentAction, policyVersion: string): Promise<ConsentsView>;
  enrollment(): Promise<EnrollmentStatus>;
  enroll(image: Uint8Array, contentType: string): Promise<EnrollmentStatus>;
  search(): Promise<SearchView>;
}

export function createFaceClient(options: FaceClientOptions): FaceClient {
  const fetchImpl = options.fetchImpl ?? fetch;
  const base = options.baseUrl.replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? 15_000;

  async function call<T>(method: "GET" | "POST", path: string, body?: BodyInit, contentType?: string): Promise<T> {
    const headers: Record<string, string> = {
      Accept: "application/json",
      Cookie: `participant_session=${options.token}`,
    };
    if (method === "POST") headers.Origin = options.origin;
    if (contentType) headers["Content-Type"] = contentType;
    let response: Response;
    try {
      response = await fetchImpl(`${base}/v1/participant/${path}`, {
        method,
        headers,
        body,
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      throw new FaceApiError(503, null);
    }
    if (!response.ok) throw new FaceApiError(response.status, await readReason(response));
    return (await response.json()) as T;
  }

  return {
    consents: async () => call<ConsentsView>("GET", "consents"),
    setConsent: async (kind, action, policyVersion) =>
      call<ConsentsView>(
        "POST",
        "consents",
        JSON.stringify({ consentKind: kind, action, policyVersion }),
        "application/json",
      ),
    enrollment: async () => (await call<{ status: EnrollmentStatus }>("GET", "face-enrollments")).status,
    enroll: async (image, contentType) => {
      if (!(SELFIE_TYPES as readonly string[]).includes(contentType)) throw new FaceApiError(422, null);
      if (image.byteLength === 0 || image.byteLength > MAX_SELFIE_BYTES) throw new FaceApiError(413, null);
      const body = new Blob([new Uint8Array(image)], { type: contentType });
      return (await call<{ status: EnrollmentStatus }>("POST", "face-enrollments", body, contentType)).status;
    },
    search: async () => call<SearchView>("POST", "face-search/queries"),
  };
}

async function readReason(response: Response): Promise<Reason | null> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "reason" in body) {
      const reason = (body as { reason: unknown }).reason;
      if (isReason(reason)) return reason;
    }
  } catch {
    // Non-JSON error bodies are ignored; only the status is kept.
  }
  return null;
}

export const CONSENT_KINDS = ["face_enrollment", "face_search"] as const satisfies readonly ConsentKind[];

export function consentGranted(view: ConsentsView, kind: ConsentKind): boolean {
  return view.consents.find((c) => c.consentKind === kind)?.action === "granted";
}

/**
 * Where the runner is on the selfie page. Both consents come before the selfie, so one
 * agreement step covers them; they are still recorded one by one.
 * - agree: at least one consent in `missing` is still to be given (before or after enrolling);
 * - selfie: both given, no selfie enrolled yet;
 * - enrolling: an enrollment attempt is in progress;
 * - ready: enrolled with both consents, searches may run;
 * - closed: the enrollment was withdrawn or deleted; only staff can reopen it.
 */
export type FaceStage =
  | { stage: "unavailable" }
  | { stage: "agree"; missing: ConsentKind[] }
  | { stage: "selfie" }
  | { stage: "enrolling" }
  | { stage: "ready" }
  | { stage: "closed" };

export function faceStage(view: ConsentsView, enrollment: EnrollmentStatus): FaceStage {
  if (!view.faceSearchAvailable) return { stage: "unavailable" };
  if (enrollment === "revoked" || enrollment === "deletion_pending" || enrollment === "deleted") return { stage: "closed" };
  if (enrollment === "pending") return { stage: "enrolling" };
  // An enrolled face needs only the search consent to search; enrolling needs both first.
  const needed: ConsentKind[] = enrollment === "active" ? ["face_search"] : [...CONSENT_KINDS];
  const missing = needed.filter((kind) => !consentGranted(view, kind));
  if (missing.length > 0) return { stage: "agree", missing };
  return enrollment === "active" ? { stage: "ready" } : { stage: "selfie" };
}

/** The consents ticked on the agreement form, in ledger order, or null when any value is unknown or none is ticked. */
export function parseAgreedKinds(values: readonly unknown[]): ConsentKind[] | null {
  if (values.length === 0 || values.length > CONSENT_KINDS.length) return null;
  if (!values.every((value) => parseConsentKind(value) !== null)) return null;
  return CONSENT_KINDS.filter((kind) => values.includes(kind));
}

/**
 * P4-010: the consents to record before a selfie is enrolled. A selfie is enrolled only when
 * both consents are granted afterwards, so every consent still missing must be among the
 * boxes the runner ticked. Returns the missing kinds in ledger order (empty when both are
 * already granted), or null when one is missing and not ticked or a ticked value is unknown.
 */
export function consentsBeforeSelfie(view: ConsentsView, ticked: readonly unknown[]): ConsentKind[] | null {
  const kinds = ticked.length > 0 ? parseAgreedKinds(ticked) : [];
  if (!kinds) return null;
  const missing = CONSENT_KINDS.filter((kind) => !consentGranted(view, kind));
  return missing.every((kind) => kinds.includes(kind)) ? missing : null;
}

/** Flash codes carried in the page URL after a form action. Fixed values only. */
export const NOTICES = ["consent_saved", "consent_withdrawn", "enrolled", "searched"] as const;
export type Notice = (typeof NOTICES)[number];
export type Failure = Reason | "unauthenticated" | "invalid" | "too_large" | "unavailable" | "consent_unticked";

const FAILURE_TEXT: Record<Failure, string> = {
  face_search_unavailable: "Selfie search is not available for this event.",
  consent_required: "Please give your consent first.",
  policy_version_mismatch: "The consent text changed. Please read it again and confirm.",
  already_enrolled: "A selfie is already enrolled for your registration. To replace it, contact the event organizer.",
  enrollment_required: "Upload a selfie before searching.",
  selfie_face_required: "We could not find exactly one face in that picture. Try another selfie with only your face, facing the camera.",
  rate_limited: "Too many attempts. Please wait an hour and try again.",
  search_rejected: "That search could not run. Please check your consents and try again.",
  provider_unavailable: "The search service is busy. Please try again shortly.",
  unauthenticated: "Please sign in again.",
  invalid: "That request was not valid.",
  too_large: "That picture is too large. Please choose one under 4 MB.",
  unavailable: "The service is not available right now. Please try again shortly.",
  consent_unticked: "Tick each box to agree before continuing.",
};

const NOTICE_TEXT: Record<Notice, string> = {
  consent_saved: "Thank you. Your consent was recorded.",
  consent_withdrawn: "Consent withdrawn. Your enrolled selfie face is being deleted and your face matches are hidden. Photos you paid for stay in your orders until the gallery closes.",
  enrolled: "Your selfie is enrolled. The picture itself was not kept.",
  searched: "Search finished.",
};

export function failureFor(error: unknown): Failure {
  if (!(error instanceof FaceApiError)) return "unavailable";
  if (error.reason) return error.reason;
  if (error.status === 401) return "unauthenticated";
  if (error.status === 413) return "too_large";
  if (error.status === 422) return "invalid";
  return "unavailable";
}

export function readFaceFlash(params: Record<string, string | string[] | undefined>): {
  notice: string | null;
  error: string | null;
  count: number | null;
  attempt: string | null;
} {
  const pick = (key: string) => {
    const value = params[key];
    return typeof value === "string" ? value : null;
  };
  const notice = pick("n");
  const error = pick("e");
  const rawCount = pick("c");
  const count = rawCount !== null && /^\d{1,5}$/.test(rawCount) ? Number(rawCount) : null;
  const rawAttempt = pick("a");
  return {
    // Changes with every failed selfie attempt, so the form starts afresh (never rendered).
    attempt: rawAttempt !== null && /^[a-z0-9]{1,12}$/.test(rawAttempt) ? rawAttempt : null,
    notice: notice && (NOTICES as readonly string[]).includes(notice) ? NOTICE_TEXT[notice as Notice] : null,
    error: error && Object.hasOwn(FAILURE_TEXT, error) ? FAILURE_TEXT[error as Failure] : null,
    count,
  };
}

export function parseConsentKind(value: unknown): ConsentKind | null {
  return value === "face_enrollment" || value === "face_search" ? value : null;
}

export function parseConsentAction(value: unknown): ConsentAction | null {
  return value === "granted" || value === "withdrawn" ? value : null;
}

export function parsePolicyVersion(value: unknown): string | null {
  return typeof value === "string" && /^[A-Za-z0-9._-]{1,64}$/.test(value) ? value : null;
}

export { parseUuidValue };
