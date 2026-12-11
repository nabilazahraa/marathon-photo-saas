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

/** Counts shown before an import is committed, when the API provides them. */
export function importImpact(batch: {
  newCount?: number | null;
  updateCount?: number | null;
  emailChangeCount?: number | null;
}): { added: number; updated: number; emailChanges: number } | null {
  const { newCount, updateCount, emailChangeCount } = batch;
  if (typeof newCount !== "number" || typeof updateCount !== "number" || typeof emailChangeCount !== "number") {
    return null;
  }
  return { added: newCount, updated: updateCount, emailChanges: emailChangeCount };
}
