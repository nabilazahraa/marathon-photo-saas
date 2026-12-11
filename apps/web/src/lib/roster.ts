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
export function rosterPath(base: string, view: { cursor?: unknown; q?: unknown } = {}): string {
  const params = new URLSearchParams();
  const q = rosterSearch(view.q);
  const cursor = parseUuid(view.cursor);
  if (q) params.set("q", q);
  if (cursor) params.set("cursor", cursor);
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
  return `Import this file? ${parts.join(" ")}`;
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
