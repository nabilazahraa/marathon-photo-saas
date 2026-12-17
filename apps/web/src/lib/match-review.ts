/**
 * P4-013: match review grouped by runner. Pure helpers for the runner list and each runner's
 * photo page: API shapes, the view and pages read from the URL, links, and the plain-language
 * state of each match. The API decides every count and what each match's state is.
 *
 * P6-027 (round 23 boards): a runner's photos are grouped by what the organizer must do
 * (waiting for you, matched to the runner, not shown to the runner), each group with its own
 * page; a match's history opens through ?history=; and the wording of the board.
 */

import type { ApiClient } from "./api-client.ts";
import { parseUuid } from "./ids.ts";
import { readFlash } from "./notices.ts";
import type { BibDetection, MatchDecision, ReviewMatch } from "./photo-library.ts";

export interface MatchRunner {
  registrationId: string;
  bibNumber: string;
  displayName: string | null;
  registrationStatus: string;
  photos: number;
  waiting: number;
  shown: number;
  rejected: number;
  hiddenByRunner: number;
  /** A re-check after a roster or bib change is still pending. */
  outdated: number;
  /** The re-check is done and the match no longer applies. */
  noLongerMatching: number;
  samplePhotoIds: string[];
}

export interface MatchRunnerPage {
  items: MatchRunner[];
  total: number;
  offset: number;
  limit: number;
  runnersWithMatches: number;
  waitingRunners: number;
  waitingMatches: number;
  /** Matches not current in the whole event; above zero while a re-check is running. */
  outdatedMatches: number;
}

/** A bib reading as the API returns it (GET detected-bibs/{id}), with how sure the reading was. */
export interface BibReading extends BibDetection {
  /** 0 to 100, or null when none was recorded. */
  detectionConfidence: number | null;
}

/** One entry of a match's history (photo_match_reviews). The API returns them in id order,
 * which is not time order (ids are random); historyNewestFirst sorts them for the page. */
export interface MatchHistoryEntry {
  id: string;
  fromDecision: MatchDecision | null;
  toDecision: MatchDecision;
  reason: string | null;
  recordedAt: string;
}

export interface MatchHistoryPage {
  items: MatchHistoryEntry[];
  nextCursor: string | null;
}

/** Runners per page; each shows up to three thumbnails (one batch request for the page). */
export const RUNNER_PAGE_SIZE = 12;
/** Photos per page in "Matched to" and "Not shown to" on a runner's page. */
export const RUNNER_PHOTO_PAGE_SIZE = 12;
/** Waiting photos are set large, so fewer to a page. */
export const WAITING_PAGE_SIZE = 6;
/** A runner's matches are loaded this many at a time (the API maximum), waiting ones first. */
export const RUNNER_MATCH_BATCH = 100;
export const MAX_RUNNER_PHOTO_PAGE = Math.ceil(RUNNER_MATCH_BATCH / RUNNER_PHOTO_PAGE_SIZE);
export const MAX_WAITING_PAGE = Math.ceil(RUNNER_MATCH_BATCH / WAITING_PAGE_SIZE);
/** The API refuses offsets past 100,000. */
export const MAX_RUNNER_PAGE = Math.floor(100_000 / RUNNER_PAGE_SIZE) + 1;

export type RunnerView = "waiting" | "all";

export function matchRunnersPath(eventId: string): string {
  return `/v1/organizer/events/${eventId}/match-runners`;
}

type Params = Record<string, string | string[] | undefined>;

function first(params: Params, name: string): string | undefined {
  const value = params[name];
  return Array.isArray(value) ? value[0] : value;
}

/** "Waiting for you" is the default view; "all" lists every runner with photos. */
export function parseRunnerView(params: Params): RunnerView {
  return first(params, "view") === "all" ? "all" : "waiting";
}

export function parsePage(params: Params, max = MAX_RUNNER_PAGE, name = "page"): number {
  const raw = first(params, name) ?? "1";
  const page = /^\d{1,7}$/.test(raw) ? Number(raw) : 1;
  return page >= 1 ? Math.min(page, max) : 1;
}

/** The page of each group on a runner's page: waiting (wpage), matched (page), not shown (opage). */
export interface RunnerPages {
  wpage: number;
  page: number;
  opage: number;
}

export function parseRunnerPages(params: Params): RunnerPages {
  return {
    wpage: parsePage(params, MAX_WAITING_PAGE, "wpage"),
    page: parsePage(params, MAX_RUNNER_PHOTO_PAGE, "page"),
    opage: parsePage(params, MAX_RUNNER_PHOTO_PAGE, "opage"),
  };
}

/** Query values for the runner list (the API client's query argument). */
export function runnerListQuery(view: RunnerView, page: number): Record<string, string> {
  return {
    ...(view === "waiting" ? { waiting: "true" } : {}),
    limit: String(RUNNER_PAGE_SIZE),
    offset: String((page - 1) * RUNNER_PAGE_SIZE),
  };
}

/** The runner list, keeping the view; page 1 and the default view leave the URL clean. */
export function runnerListHref(base: string, view: RunnerView, page = 1): string {
  const query = new URLSearchParams();
  if (view === "all") query.set("view", "all");
  if (page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `${base}?${text}` : base;
}

/** One runner's photo page, remembering which list view to go back to. */
export function runnerHref(
  base: string,
  registrationId: string,
  options: {
    view?: RunnerView;
    cursor?: string | null;
    wpage?: number;
    page?: number;
    opage?: number;
    correct?: string | null;
    history?: string | null;
    anchor?: string | null;
  } = {},
): string {
  const query = new URLSearchParams();
  if (options.view === "all") query.set("view", "all");
  if (options.cursor) query.set("cursor", options.cursor);
  for (const name of ["wpage", "page", "opage"] as const) {
    const value = options[name];
    if (value && value > 1) query.set(name, String(value));
  }
  if (options.correct) query.set("correct", options.correct);
  if (options.history) query.set("history", options.history);
  const text = query.toString();
  return `${base}/runners/${registrationId}${text ? `?${text}` : ""}${options.anchor ? `#${options.anchor}` : ""}`;
}

/**
 * Where a review action returns: the runner's page (same group pages, scrolled to the photo)
 * when it came from one, otherwise the runner list. Every part is validated, so a form can
 * never send the organizer anywhere else.
 */
export function runnerReturnPath(
  orgId: string,
  eventId: string,
  values: { runner: unknown; cursor: unknown; matchId: unknown; view: unknown; wpage?: unknown; page?: unknown; opage?: unknown },
): string {
  const base = `/dashboard/o/${orgId}/events/${eventId}/review`;
  const runner = parseUuid(values.runner);
  const view: RunnerView = values.view === "all" ? "all" : "waiting";
  if (!runner) return runnerListHref(base, view);
  const match = parseUuid(values.matchId);
  const text = (value: unknown) => (typeof value === "string" ? value : undefined);
  const pages = parseRunnerPages({ wpage: text(values.wpage), page: text(values.page), opage: text(values.opage) });
  return runnerHref(base, runner, { view, cursor: parseUuid(values.cursor), ...pages, anchor: match ? `match-${match}` : null });
}

export type MatchTone = "ok" | "wait" | "off";

export interface MatchState {
  key: "waiting" | "shown" | "approved" | "rejected" | "hidden" | "removed" | "outdated" | "gone";
  /** The tag on the photo. */
  label: string;
  tone: MatchTone;
  /** One short sentence for the organizer, or "" when the tag says it all. */
  hint: string;
}

/** The plain-language state of a match, as the API reports it. */
export function matchState(
  match: Pick<ReviewMatch, "decision" | "reviewedAt" | "isActive" | "outdated" | "shownWithoutReview" | "hiddenByRunner">,
): MatchState {
  if (match.decision === "rejected") {
    if (match.reviewedAt) return { key: "rejected", label: "Rejected", tone: "off", hint: "You or a colleague rejected it." };
    return match.hiddenByRunner
      ? { key: "hidden", label: "Hidden by runner", tone: "off", hint: "The runner said it isn’t them." }
      : {
          key: "removed",
          label: "Removed automatically",
          tone: "off",
          hint: "The runner withdrew face search consent, or is no longer active on the roster.",
        };
  }
  if (match.outdated) {
    return { key: "outdated", label: "Out of date", tone: "off", hint: "Being re-checked after a roster or bib change." };
  }
  if (!match.isActive) {
    return {
      key: "gone",
      label: "No longer matches",
      tone: "off",
      hint:
        match.decision === "approved"
          ? "Approved earlier, but after a roster or bib change it no longer points to this runner."
          : "After a roster or bib change it no longer points to this runner.",
    };
  }
  if (match.decision === "approved") return { key: "approved", label: "Approved", tone: "ok", hint: "Approved by staff." };
  if (match.shownWithoutReview) return { key: "shown", label: "Shown", tone: "ok", hint: "" };
  return { key: "waiting", label: "Waiting for you", tone: "wait", hint: "" };
}

/** The three groups of a runner's page, each in the order the API returned the matches. */
export function groupMatches<T extends Parameters<typeof matchState>[0]>(
  matches: T[],
): { waiting: T[]; matched: T[]; off: T[] } {
  const groups = { waiting: [] as T[], matched: [] as T[], off: [] as T[] };
  for (const match of matches) {
    const key = matchState(match).key;
    (key === "waiting" ? groups.waiting : key === "shown" || key === "approved" ? groups.matched : groups.off).push(match);
  }
  return groups;
}

/** The tag on a photo, saying so when the runner can't see a matched photo (not published). */
export function tileTag(
  match: Pick<ReviewMatch, "currentEligibility">,
  state: MatchState,
): { label: string; tone: MatchTone; unpublished: boolean } {
  if ((state.key === "shown" || state.key === "approved") && !match.currentEligibility) {
    return { label: state.key === "approved" ? "Approved, not published" : "Not published", tone: "off", unpublished: true };
  }
  return { label: state.label, tone: state.tone, unpublished: false };
}

/** Which review buttons a photo gets. Staff never override the runner's own "This isn't me",
 * nor an automatic removal. Out-of-date and no-longer-matching photos get Fix the bib; an old
 * approval among them also keeps Undo (P6-027 review: staff can clear it before a re-check could
 * show it again; the API allows it). Face matches are never approved by hand (the API refuses
 * them), nor are a non-active runner's. */
export function tileActions(
  match: Pick<ReviewMatch, "sourceKind" | "detectedBibId" | "decision">,
  state: MatchState,
  runnerActive: boolean,
): { approve: boolean; reject: boolean; undo: boolean; fix: boolean } {
  const fix = match.sourceKind === "bib" && Boolean(match.detectedBibId) && state.key !== "hidden" && state.key !== "removed";
  switch (state.key) {
    case "waiting":
      return { approve: match.sourceKind !== "face" && runnerActive, reject: true, undo: false, fix };
    case "shown":
      return { approve: false, reject: true, undo: false, fix };
    case "approved":
    case "rejected":
      return { approve: false, reject: false, undo: true, fix };
    case "outdated":
    case "gone":
      return { approve: false, reject: false, undo: match.decision === "approved", fix };
    default:
      return { approve: false, reject: false, undo: false, fix };
  }
}

export function foundByLabel(kind: string): string {
  return kind === "face" ? "Found by face" : kind === "manual" ? "Added by staff" : "Found by bib";
}

/** How sure the bib reading was; once fixed, the first reading's. Confidence is 0 to 100. */
export function confidenceLine(detection: Pick<BibReading, "bibCandidate" | "correctedBibNumber" | "detectionConfidence">): string {
  const raw = detection.detectionConfidence;
  const pct = typeof raw === "number" && Number.isFinite(raw) && raw >= 0 && raw <= 100 ? Math.round(raw) : null;
  if (detection.correctedBibNumber) {
    return pct === null
      ? `Fixed by staff. First read as ${detection.bibCandidate}; no confidence was recorded.`
      : `Fixed by staff. First read as ${detection.bibCandidate}, with ${pct}% confidence.`;
  }
  return pct === null ? "No confidence recorded for this reading" : `Read with ${pct}% confidence`;
}

/** The reasons the app stores when a reviewer adds no note (photo-library.ts), and the runner's
 * own "This isn't me" (the API's NOT_ME_REASON); history leaves them out. */
export const STORED_DEFAULT_REASONS = [
  "Approved in match review",
  "Rejected in match review",
  "Reset to candidate in match review",
] as const;
export const NOT_ME_REASON = "The runner said this photo is not them";

/** One history entry in words, with the reviewer's own note if there was one. */
export function historyLine(entry: Pick<MatchHistoryEntry, "fromDecision" | "toDecision" | "reason">): {
  label: string;
  note: string | null;
} {
  const reason = entry.reason?.trim() || null;
  const notMe = reason === NOT_ME_REASON;
  const label =
    entry.fromDecision === null && entry.toDecision === "candidate"
      ? "Matched"
      : entry.toDecision === "approved"
        ? "Approved"
        : entry.toDecision === "rejected"
          ? notMe
            ? "Hidden by runner"
            : "Rejected"
          : "Undone";
  const note = reason && !notMe && !(STORED_DEFAULT_REASONS as readonly string[]).includes(reason) ? reason : null;
  return { label, note };
}

/** History newest first, as the board shows it; equal times keep a fixed order (by id). */
export function historyNewestFirst<T extends Pick<MatchHistoryEntry, "id" | "recordedAt">>(items: T[]): T[] {
  const time = (entry: T) => {
    const value = Date.parse(entry.recordedAt);
    return Number.isNaN(value) ? -Infinity : value;
  };
  return [...items].sort((a, b) => time(b) - time(a) || (a.id < b.id ? 1 : a.id > b.id ? -1 : 0));
}

/** "13 Dec, 18:40" in the event's timezone. */
export function historyTime(iso: string, timeZone: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
  try {
    return new Intl.DateTimeFormat("en-GB", { ...options, timeZone }).format(date);
  } catch {
    return new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" }).format(date);
  }
}

/** "12 photos" style counts. */
export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString("en-GB")} ${count === 1 ? one : many}`;
}

export function runnerName(runner: Pick<MatchRunner, "displayName">): string {
  return runner.displayName?.trim() || "Name not given";
}

/** The runner's first name as the board addresses them ("Approve, this is Ayesha"), or null. */
export function firstName(displayName: string | null | undefined): string | null {
  return displayName?.trim().split(/\s+/)[0] || null;
}

export function registrationNote(status: string): string | null {
  return status === "active" ? null : status === "withdrawn" ? "Withdrawn" : status === "disputed" ? "Disputed" : "Not active";
}

/** The page's flash message; on a runner's page, Approved and Rejected name the runner. */
export function reviewFlash(params: Params, runner: string | null): { notice: string | null; error: string | null } {
  const flash = readFlash(params);
  const code = first(params, "notice");
  if (flash.notice && runner && (code === "match_approved" || code === "match_rejected")) {
    return { ...flash, notice: flash.notice.replace("The runner", runner) };
  }
  return flash;
}

/**
 * Wraps a client so a page can tell whether any thumbnail request failed (busy or unreachable):
 * thumbnailUrls leaves failed photos as placeholders without saying so.
 */
export function watchFailures(client: Pick<ApiClient, "send">): { client: Pick<ApiClient, "send">; failed: () => boolean } {
  let failed = false;
  return {
    client: {
      send: async <T>(...args: Parameters<ApiClient["send"]>): Promise<T> => {
        try {
          return await client.send<T>(...args);
        } catch (error) {
          failed = true;
          throw error;
        }
      },
    },
    failed: () => failed,
  };
}
