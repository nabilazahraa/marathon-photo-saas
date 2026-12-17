import { parseUuid } from "./ids.ts";

/** Longest roster search the API accepts (P4-009). */
export const MAX_ROSTER_SEARCH = 100;

/** A roster search term from the URL or a form: trimmed, or undefined when blank or too long. */
export function rosterSearch(value: unknown): string | undefined {
  const trimmed = typeof value === "string" ? value.trim() : "";
  return trimmed && trimmed.length <= MAX_ROSTER_SEARCH ? trimmed : undefined;
}

/**
 * The roster page with its search and page kept. The cursor is an opaque registration id and
 * is dropped unless it is one; the search is URL-encoded, so nothing typed shapes the path.
 */
export function rosterPath(base: string, view: { cursor?: unknown; q?: unknown; runner?: unknown } = {}): string {
  const params = new URLSearchParams();
  const q = rosterSearch(view.q);
  const cursor = parseUuid(view.cursor);
  // P6-023: the runner open in the Manage panel, kept only when it is a registration id.
  const runner = parseUuid(view.runner);
  if (q) params.set("q", q);
  if (cursor) params.set("cursor", cursor);
  if (runner) params.set("runner", runner);
  const search = params.toString();
  return `${base}/roster${search ? `?${search}` : ""}`;
}

const IMPACT = /^[0-9a-f]{32}$/;

/** What committing an import would do, when the API provides it (P4-009). */
export interface ImportImpact {
  added: number;
  updated: number;
  emailChanges: number;
  signInEnds: number;
  tooManyChanges: boolean;
  token: string;
}

export function importImpact(batch: {
  newCount?: number | null;
  updateCount?: number | null;
  emailChangeCount?: number | null;
  signInEndCount?: number | null;
  tooManyChanges?: boolean | null;
  impact?: string | null;
}): ImportImpact | null {
  const { newCount, updateCount, emailChangeCount, signInEndCount, tooManyChanges, impact } = batch;
  const counts = [newCount, updateCount, emailChangeCount, signInEndCount];
  if (!counts.every((n) => typeof n === "number") || typeof impact !== "string" || !IMPACT.test(impact)) {
    return null;
  }
  return {
    added: newCount as number,
    updated: updateCount as number,
    emailChanges: emailChangeCount as number,
    signInEnds: signInEndCount as number,
    tooManyChanges: tooManyChanges === true,
    token: impact,
  };
}

/** The confirmation shown before an import that signs runners out. */
export function importWarning(impact: Pick<ImportImpact, "emailChanges" | "signInEnds">): string {
  return `Import this file? ${importWarningParts(impact).join(" ")}`;
}

/** P6-023: each consequence of the import on its own, for the confirm box's list. */
export function importWarningParts(impact: Pick<ImportImpact, "emailChanges" | "signInEnds">): string[] {
  const parts: string[] = [];
  if (impact.emailChanges > 0) {
    parts.push(
      `${impact.emailChanges} ${impact.emailChanges === 1 ? "runner's email changes" : "runners' emails change"}: each is signed out, sign-in codes already sent stop working, their face search consent and enrolled face are cleared, and photos found by face are hidden until they enrol again.`,
    );
  }
  if (impact.signInEnds > 0) {
    parts.push(
      `${impact.signInEnds} active ${impact.signInEnds === 1 ? "runner is" : "runners are"} withdrawn: they can no longer sign in and their enrolled face stops working.`,
    );
  }
  return parts;
}

/** The impact token from the commit form, or null; it only travels as a query value. */
export function impactToken(value: unknown): string | null {
  return typeof value === "string" && IMPACT.test(value) ? value : null;
}

/**
 * The API request that commits or discards a checked import. The API client refuses a path
 * with a query string in it, so the commit's impact token goes in `query`. A commit without
 * its token is refused here: the API would skip its changed-roster check.
 */
export function importDecision(
  api: string,
  importId: string,
  intent: "commit" | "discard",
  impact: string | null,
): { path: string; query?: { impact: string } } {
  const path = `${api}/registrations/imports/${importId}/${intent}`;
  if (intent === "discard") return { path };
  if (!impact) throw new Error("An import commit needs its impact token");
  return { path, query: { impact } };
}

/* P6-023 (round 19): the roster page's words and states, as pure functions. ---------------- */

/** Whole numbers as the page shows them: 1,240. */
export function count(n: number): string {
  return new Intl.NumberFormat("en-GB").format(n);
}

/** "a", "a or b", "a, b or c". */
export function orList(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} or ${items[items.length - 1]}`;
}

/**
 * The event's active race codes for the file guide, or null when they are not known (the
 * races did not load, or there are more than one page of them). An empty list means the event
 * has no active race, and then the API accepts any race text.
 */
export function activeRaceCodes(
  races: { items: readonly { code: string; status: string }[]; nextCursor?: string | null } | null,
): string[] | null {
  if (!races || races.nextCursor) return null;
  return races.items.filter((race) => race.status === "active").map((race) => race.code);
}

/** What the race_category column takes, from the event's real races. */
export function raceRule(codes: readonly string[] | null): string {
  if (codes === null) return "Up to 120 characters. While the event has active races, one of their codes, in any case.";
  if (codes.length === 0) return "Up to 120 characters. Any text while the event has no active races.";
  return `Up to 120 characters. While the event has active races, one of their codes, in any case: ${orList(codes)}.`;
}

/**
 * Every problem code the API reports for a roster file (apps/api roster.py and
 * routers/roster.py), in plain words with how to fix it. The order is the order a file is
 * checked in; a code missing here is shown as itself (problemWording).
 */
export const ROSTER_PROBLEMS: Readonly<Record<string, { problem: string; fix: string }>> = {
  "file.encoding": { problem: "The file is not UTF-8 text", fix: "Save it as CSV UTF-8 and check it again." },
  "file.malformed": { problem: "The file is not a readable CSV", fix: "Save it again as CSV and check it again." },
  "file.empty": { problem: "The file is empty", fix: "Choose the file with your runners in it." },
  "file.unknown_column": { problem: "A column name is not one we know", fix: "Remove or rename it; see What the file needs." },
  "file.duplicate_column": { problem: "A column appears twice", fix: "Keep one of them." },
  "file.missing_column": { problem: "A required column is missing", fix: "The file needs bib, email and status columns." },
  "file.no_rows": { problem: "The file has no runners", fix: "Add a row for each runner under the headings." },
  "file.too_many_rows": { problem: "More than 20,000 rows", fix: "Split it into smaller files." },
  "row.malformed": { problem: "The row has the wrong number of cells", fix: "Check for stray commas or quotes." },
  "event_id.mismatch": { problem: "The row is for another event", fix: "Remove the row or fix its event_id." },
  "bib_number.missing": { problem: "No bib", fix: "Every row needs a bib." },
  "bib_number.invalid": { problem: "The bib has characters we don’t accept", fix: "Letters, digits and hyphens, up to 32." },
  "bib_number.duplicate_in_file": { problem: "Bib used twice in this file", fix: "Each runner needs their own bib." },
  "bib_number.deleted_in_event": { problem: "That runner was deleted for privacy", fix: "Their bib can’t be imported again." },
  "email.missing": { problem: "No email", fix: "Every runner signs in with their email." },
  "email.invalid": { problem: "Email is not a valid address", fix: "Check for spaces or a missing @." },
  "email.duplicate_in_file": { problem: "Email used twice in this file", fix: "Each runner needs their own email." },
  "email.exists_in_event": {
    problem: "Another runner on the roster has this email",
    fix: "Correct that runner’s email below, or give this row another one.",
  },
  "status.missing": { problem: "No status", fix: "Write active or withdrawn." },
  "status.invalid": { problem: "Status is not active or withdrawn", fix: "Write active or withdrawn." },
  "display_name.too_long": { problem: "Name over 200 characters", fix: "Shorten it." },
  "race_category.too_long": { problem: "Race over 120 characters", fix: "Shorten it." },
  "race_category.unknown": { problem: "Race is not an active race code", fix: "Use an active race code, or leave it blank." },
};

/** A problem code in plain words; a code the page does not know yet is shown as itself. */
export function problemWording(
  code: string,
  raceCodes: readonly string[] | null = null,
): { problem: string; fix: string; known: boolean } {
  const known = Object.hasOwn(ROSTER_PROBLEMS, code) ? ROSTER_PROBLEMS[code] : undefined;
  if (!known) return { problem: code, fix: "Check this against What the file needs.", known: false };
  if (code === "race_category.unknown" && raceCodes && raceCodes.length > 0) {
    return {
      problem: known.problem,
      fix: `Use one of the active race codes (${orList(raceCodes)}), in any case, or leave race_category blank.`,
      known: true,
    };
  }
  return { ...known, known: true };
}

/** A problem that stops the whole file (reported on row 1) rather than one row. */
export function isFileProblem(code: string): boolean {
  return code.startsWith("file.");
}

export type ImportStage = "choose" | "check" | "failed" | "unreadable" | "imported" | "discarded";

/**
 * Where an import stands. The API marks a discarded file "failed" with no problems, so a failed
 * file without problems reads as discarded; one whose only problems are file problems could not
 * be read at all.
 */
export function importStage(
  batch: { status: string; rejectedCount: number; errors: readonly { codes: readonly string[] }[] } | null,
): ImportStage {
  if (!batch) return "choose";
  if (batch.status === "uploaded") return "check";
  if (batch.status === "completed") return "imported";
  if (batch.status !== "failed") return "choose";
  if (batch.errors.length === 0) return batch.rejectedCount === 0 ? "discarded" : "failed";
  return batch.errors.every((e) => e.codes.length > 0 && e.codes.every(isFileProblem)) ? "unreadable" : "failed";
}

export type StepState = "now" | "done" | "next" | "bad" | "off";

/** The three steps (choose the CSV, check it, import) for each stage. */
export function importSteps(stage: ImportStage): [StepState, StepState, StepState] {
  switch (stage) {
    case "check":
      return ["done", "done", "now"];
    case "failed":
    case "unreadable":
      return ["done", "bad", "next"];
    case "imported":
      return ["done", "done", "done"];
    case "discarded":
      return ["done", "done", "off"];
    default:
      return ["now", "next", "next"];
  }
}

export interface ProblemGroup {
  code: string;
  problem: string;
  fix: string;
  known: boolean;
  rows: number[];
}

/** The reported rows grouped by problem, the most common first, then in checking order. */
export function groupProblems(
  errors: readonly { rowNumber: number; codes: readonly string[] }[],
  raceCodes: readonly string[] | null = null,
): ProblemGroup[] {
  const byCode = new Map<string, Set<number>>();
  for (const error of errors) {
    for (const code of error.codes) {
      const rows = byCode.get(code) ?? new Set<number>();
      rows.add(error.rowNumber);
      byCode.set(code, rows);
    }
  }
  const order = Object.keys(ROSTER_PROBLEMS);
  const rank = (code: string) => (order.includes(code) ? order.indexOf(code) : order.length);
  return [...byCode.entries()]
    .map(([code, rows]) => ({ code, ...problemWording(code, raceCodes), rows: [...rows].sort((a, b) => a - b) }))
    .sort((a, b) => b.rows.length - a.rows.length || rank(a.code) - rank(b.code) || (a.code < b.code ? -1 : 1));
}

/** Row numbers, the first few then how many more: "51, 52, 53 and 37 more". */
export function rowsText(rows: readonly number[], shown = 3): string {
  const head = rows.slice(0, shown).map(String).join(", ");
  return rows.length > shown ? `${head} and ${count(rows.length - shown)} more` : head;
}

/**
 * Rows already on the roster that the file leaves as they are: every accepted row is a new
 * runner or one already on the roster, so this is what is left. Null if the counts disagree.
 */
export function upToDate(acceptedCount: number, impact: Pick<ImportImpact, "added" | "updated">): number | null {
  const left = acceptedCount - impact.added - impact.updated;
  return left >= 0 ? left : null;
}

/** The line above the runners list. Bibs are in bib order, 100 a page. */
export function pageLine(items: readonly { bibNumber: string }[], searching: boolean): string {
  const n = items.length;
  const first = items[0]?.bibNumber;
  const last = items[n - 1]?.bibNumber;
  if (first === undefined || last === undefined) return "";
  const scrolls = n > 10 ? " The list scrolls." : "";
  if (searching) return `${count(n)} ${n === 1 ? "runner matches" : "runners match"} the search on this page, in bib order.${scrolls}`;
  if (n === 1) return `Bib ${first}: 1 runner on this page.`;
  return `Bibs ${first} to ${last}: ${count(n)} runners on this page, in bib order.${scrolls}`;
}

/** The tag a runner carries: only withdrawn, disputed and privacy-deleted runners have one. */
export function runnerTag(status: string): string | null {
  if (status === "active") return null;
  if (status === "withdrawn") return "Withdrawn";
  if (status === "disputed") return "Disputed";
  if (status === "deleted") return "Deleted";
  return status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ");
}
