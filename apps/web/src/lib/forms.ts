import type { ErrorCode } from "./notices.ts";

/** Form parsing for server actions. Values are re-validated by the API. */

export class FormError extends Error {
  /** Optional fixed error code (a key of ERRORS in notices.ts); unset means "invalid". */
  readonly code: ErrorCode | undefined;
  constructor(message: string, code?: ErrorCode) {
    super(message);
    this.name = "FormError";
    this.code = code;
  }
}

export function text(form: FormData, name: string, max = 200): string {
  const value = form.get(name);
  const trimmed = typeof value === "string" ? value.trim() : "";
  if (!trimmed) throw new FormError(`${name} is required`);
  if (trimmed.length > max) throw new FormError(`${name} is too long`);
  return trimmed;
}

/** A plausible email: one @, no spaces, at most 320 characters. The API normalizes and decides. */
export function email(form: FormData, name: string): string {
  const value = text(form, name, 320);
  if (!/^[^\s@]+@[^\s@]+$/.test(value)) throw new FormError(`${name} is invalid`);
  return value;
}

export function optionalText(form: FormData, name: string, max = 200): string | null {
  const value = form.get(name);
  const trimmed = typeof value === "string" ? value.trim() : "";
  if (trimmed.length > max) throw new FormError(`${name} is too long`);
  return trimmed || null;
}

export function oneOf<T extends string>(form: FormData, name: string, allowed: readonly T[]): T {
  const value = form.get(name);
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) return value as T;
  throw new FormError(`${name} is invalid`);
}

export function integer(form: FormData, name: string, min: number, max: number): number {
  const value = optionalInteger(form, name, min, max);
  if (value === null) throw new FormError(`${name} is required`);
  return value;
}

export function optionalInteger(
  form: FormData,
  name: string,
  min: number,
  max: number,
): number | null {
  const raw = form.get(name);
  const value = typeof raw === "string" ? raw.trim() : "";
  if (!value) return null;
  if (!/^-?\d+$/.test(value)) throw new FormError(`${name} must be a whole number`);
  const parsed = Number(value);
  if (!Number.isSafeInteger(parsed) || parsed < min || parsed > max) {
    throw new FormError(`${name} is out of range`);
  }
  return parsed;
}

export function slug(form: FormData, name: string, max = 63): string {
  const value = text(form, name, max).toLowerCase();
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(value)) {
    throw new FormError(`${name} may use lowercase letters, digits and single hyphens`);
  }
  return value;
}

export function currency(form: FormData, name: string): string {
  const value = text(form, name, 3).toUpperCase();
  if (!/^[A-Z]{3}$/.test(value)) throw new FormError(`${name} must be a 3-letter code`);
  return value;
}

/**
 * Converts a `datetime-local` value entered in the event's timezone to an ISO instant.
 * Returns null for an empty field.
 */
export function localDateTime(form: FormData, name: string, timeZone: string): string | null {
  const raw = form.get(name);
  const value = typeof raw === "string" ? raw.trim() : "";
  if (!value) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) throw new FormError(`${name} is invalid`);
  const [, y, mo, d, h, mi] = match.map(Number) as [number, number, number, number, number, number];
  const asUtc = Date.UTC(y, mo - 1, d, h, mi);
  const offset = zoneOffsetMs(asUtc, timeZone);
  const instant = new Date(asUtc - zoneOffsetMs(asUtc - offset, timeZone));
  if (Number.isNaN(instant.getTime())) throw new FormError(`${name} is invalid`);
  return instant.toISOString();
}

function zoneOffsetMs(instant: number, timeZone: string): number {
  let parts;
  try {
    parts = new Intl.DateTimeFormat("en-US", {
      timeZone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).formatToParts(new Date(instant));
  } catch {
    throw new FormError("timezone is invalid");
  }
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  const local = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"), get("second"));
  return local - instant;
}

/** Inverse of localDateTime, for prefilling a `datetime-local` input. */
export function toLocalInput(iso: string | null, timeZone: string): string {
  if (!iso) return "";
  const instant = new Date(iso).getTime();
  if (Number.isNaN(instant)) return "";
  let offset;
  try {
    offset = zoneOffsetMs(instant, timeZone);
  } catch {
    return "";
  }
  return new Date(instant + offset).toISOString().slice(0, 16);
}
