/**
 * P4-013: match review grouped by runner. Pure helpers for the runner list and each runner's
 * photo page: API shapes, the view and page read from the URL, links, and the plain-language
 * state of each match. The API decides every count and what each match's state is.
 */

import { parseUuid } from "./ids.ts";
import type { ReviewMatch } from "./photo-library.ts";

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

/** Runners per page; each shows up to three thumbnails, and each thumbnail is one API call. */
export const RUNNER_PAGE_SIZE = 12;
/** Photos per page on a runner's page. */
export const RUNNER_PHOTO_PAGE_SIZE = 12;
/** A runner's matches are loaded this many at a time (the API maximum), waiting ones first. */
export const RUNNER_MATCH_BATCH = 100;
export const MAX_RUNNER_PHOTO_PAGE = Math.ceil(RUNNER_MATCH_BATCH / RUNNER_PHOTO_PAGE_SIZE);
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

export function parsePage(params: Params, max = MAX_RUNNER_PAGE): number {
  const raw = first(params, "page") ?? "1";
  const page = /^\d{1,7}$/.test(raw) ? Number(raw) : 1;
  return page >= 1 ? Math.min(page, max) : 1;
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
    page?: number;
    correct?: string | null;
    anchor?: string | null;
  } = {},
): string {
  const query = new URLSearchParams();
  if (options.view === "all") query.set("view", "all");
  if (options.cursor) query.set("cursor", options.cursor);
  if (options.page && options.page > 1) query.set("page", String(options.page));
  if (options.correct) query.set("correct", options.correct);
  const text = query.toString();
  return `${base}/runners/${registrationId}${text ? `?${text}` : ""}${options.anchor ? `#${options.anchor}` : ""}`;
}

/**
 * Where a review action returns: the runner's page (same photo page, scrolled to the photo)
 * when it came from one, otherwise the runner list. Every part is validated, so a form can
 * never send the organizer anywhere else.
 */
export function runnerReturnPath(
  orgId: string,
  eventId: string,
  values: { runner: unknown; cursor: unknown; matchId: unknown; view: unknown; page?: unknown },
): string {
  const base = `/dashboard/o/${orgId}/events/${eventId}/review`;
  const runner = parseUuid(values.runner);
  const view: RunnerView = values.view === "all" ? "all" : "waiting";
  if (!runner) return runnerListHref(base, view);
  const match = parseUuid(values.matchId);
  const page = typeof values.page === "string" ? parsePage({ page: values.page }, MAX_RUNNER_PHOTO_PAGE) : 1;
  return runnerHref(base, runner, { view, cursor: parseUuid(values.cursor), page, anchor: match ? `match-${match}` : null });
}

export type MatchTone = "ok" | "warn" | "off" | "bad";

export interface MatchState {
  key: "waiting" | "shown" | "approved" | "rejected" | "hidden" | "removed" | "outdated" | "gone";
  label: string;
  tone: MatchTone;
  /** One short sentence for the organizer. */
  hint: string;
}

/** The plain-language state of a match, as the API reports it. */
export function matchState(
  match: Pick<
    ReviewMatch,
    "decision" | "reviewedAt" | "isActive" | "outdated" | "shownWithoutReview" | "hiddenByRunner" | "sourceKind"
  >,
): MatchState {
  if (match.decision === "rejected") {
    if (match.reviewedAt) {
      return { key: "rejected", label: "Rejected", tone: "off", hint: "You or a colleague rejected this photo. The runner doesn't see it." };
    }
    return match.hiddenByRunner
      ? { key: "hidden", label: "Hidden by runner", tone: "off", hint: "The runner said this isn't them, so it's hidden from them." }
      : {
          key: "removed",
          label: "Removed automatically",
          tone: "off",
          hint: "Removed because the runner withdrew face search consent or is no longer active on the roster.",
        };
  }
  if (match.outdated) {
    return {
      key: "outdated",
      label: "Out of date",
      tone: "off",
      hint: "The roster or a bib reading changed, and this match is being re-checked. The runner doesn't see it until then.",
    };
  }
  if (!match.isActive) {
    return {
      key: "gone",
      label: "No longer matches",
      tone: "off",
      hint:
        match.decision === "approved"
          ? "Approved earlier, but after a roster or bib change the photo no longer points to this runner, so they don't see it."
          : "After a roster or bib change, the photo no longer points to this runner, so they don't see it.",
    };
  }
  if (match.decision === "approved") {
    return { key: "approved", label: "Approved", tone: "ok", hint: "Approved by staff. The runner sees this photo." };
  }
  if (match.shownWithoutReview) {
    return {
      key: "shown",
      label: "Shown to runner",
      tone: "ok",
      hint: "Shown to the runner without review (found by face, or by a bib on the runner). Reject it if it isn't them.",
    };
  }
  return {
    key: "waiting",
    label: "Waiting for you",
    tone: "warn",
    hint:
      match.sourceKind === "face"
        ? "The face match no longer applies on its own. Reject it if this isn't the runner."
        : "The number wasn't read on a person (for example a banner). Approve it only if this is the runner.",
  };
}

export function foundByLabel(kind: string): string {
  return kind === "face" ? "Found by face" : kind === "manual" ? "Added by staff" : "Found by bib";
}

/** Waiting photos first, then the rest in the order the API returned them. */
export function waitingFirst<T extends Parameters<typeof matchState>[0]>(matches: T[]): T[] {
  const rank = (m: T) => (matchState(m).key === "waiting" ? 0 : 1);
  return matches.map((m, i) => ({ m, i })).sort((a, b) => rank(a.m) - rank(b.m) || a.i - b.i).map(({ m }) => m);
}

/** "12 photos" style counts. */
export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

export function runnerName(runner: Pick<MatchRunner, "displayName">): string {
  return runner.displayName?.trim() || "Name not given";
}

export function registrationNote(status: string): string | null {
  return status === "active" ? null : status === "withdrawn" ? "Withdrawn" : status === "disputed" ? "Disputed" : "Not active";
}
