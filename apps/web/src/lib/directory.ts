import type { Query } from "./api-client.ts";

/** Public directory search from untrusted URL parameters (P2-017). */
export interface DirectorySearch {
  name: string;
  from: string;
  before: string;
  cursor: string;
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const CURSOR = /^[A-Za-z0-9_-]{1,200}$/;

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

function validDate(value: string): string {
  if (!DATE.test(value)) return "";
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value ? "" : value;
}

export function parseDirectorySearch(
  params: Record<string, string | string[] | undefined>,
): DirectorySearch {
  const cursor = first(params.cursor);
  return {
    name: first(params.name).trim().slice(0, 100),
    from: validDate(first(params.from)),
    before: validDate(first(params.before)),
    cursor: CURSOR.test(cursor) ? cursor : "",
  };
}

/** Dates are whole UTC days: `from` inclusive, `before` exclusive, as the API defines. */
export function directoryQuery(search: DirectorySearch): Query {
  return {
    name: search.name || undefined,
    startsFrom: search.from ? `${search.from}T00:00:00Z` : undefined,
    startsBefore: search.before ? `${search.before}T00:00:00Z` : undefined,
    cursor: search.cursor || undefined,
  };
}

export function directoryHref(search: DirectorySearch, cursor?: string): string {
  const params = new URLSearchParams();
  if (search.name) params.set("name", search.name);
  if (search.from) params.set("from", search.from);
  if (search.before) params.set("before", search.before);
  if (cursor) params.set("cursor", cursor);
  const value = params.toString();
  return value ? `/?${value}` : "/";
}
