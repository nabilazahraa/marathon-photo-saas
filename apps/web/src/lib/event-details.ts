/**
 * P6-021 (round 17 boards): pure helpers for the staff "Details and branding" pages, the event
 * details form's "Runners see" read-back, the branding rows beside it and the brand colour's
 * readability check.
 */
import { brandTheme, DEFAULT_BRAND, normalizeHex, READABLE_RATIO } from "./brand-color.ts";

/** An IANA name as the tz database spells it: every segment starts with a capital. */
const CANONICAL_ZONE = /^[A-Z][A-Za-z0-9_+-]*(\/[A-Z][A-Za-z0-9_+-]*)*$/;

/**
 * Whether a timezone name is one the browser (or Node) knows, spelled as the API takes it.
 * Intl also accepts wrong casing ("asia/karachi", which the API refuses), and its ICU data turns
 * some current names into older ones (Asia/Kolkata comes back as Asia/Calcutta, Etc/UTC as UTC),
 * so a name passes when Intl accepts it and it either comes back unchanged or comes back as a
 * different name while spelled with the tz database's capitals (review round 2). A name that
 * differs from Intl's only in casing warns.
 */
export function knownTimezone(name: string): boolean {
  const value = name.trim();
  if (!value) return false;
  try {
    const resolved = new Intl.DateTimeFormat("en-GB", { timeZone: value }).resolvedOptions().timeZone;
    if (resolved === value) return true;
    // Only the casing differs ("ASIA/KARACHI"): the API refuses it.
    if (resolved.toLowerCase() === value.toLowerCase()) return false;
    return CANONICAL_ZONE.test(value);
  } catch {
    return false;
  }
}

export interface ReadBack {
  text: string;
  /** Not scheduled, or a timezone runners' pages cannot show. */
  warn: boolean;
}

const WALL = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/;

/**
 * The start as runners read it on the event page ("13 Dec 2026, 06:00 (Asia/Karachi)"), from
 * the form's datetime-local value, which is already the wall time in the event's timezone.
 */
export function runnersSee(localInput: string, timezone: string): ReadBack {
  const match = WALL.exec(localInput.trim());
  if (!match) return { text: "Not scheduled. Add a start date before publishing.", warn: true };
  const zone = timezone.trim();
  if (!knownTimezone(zone)) {
    return { text: "Check the timezone: use an IANA name, for example Asia/Karachi.", warn: true };
  }
  const [, y, mo, d, h, mi] = match.map(Number) as [number, number, number, number, number, number];
  // The same format as the event page (formatDateTime), read in UTC so the wall time stays put.
  const text = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(
    new Date(Date.UTC(y, mo - 1, d, h, mi)),
  );
  return { text: `${text} (${zone})`, warn: false };
}

export interface BrandingRow {
  key: "cover" | "logo" | "colour";
  label: string;
  set: boolean;
}

/** Where the event's branding stands, for the details page's Branding panel. */
export function brandingRows(event: { hasCover: boolean; hasLogo: boolean; brandPrimaryColor: string | null }): BrandingRow[] {
  const colour = normalizeHex(event.brandPrimaryColor);
  return [
    { key: "cover", label: "Cover image", set: event.hasCover },
    { key: "logo", label: "Logo", set: event.hasLogo },
    {
      key: "colour",
      label: colour ? `Brand colour ${colour}` : "Brand colour: the fotosho indigo until you pick one",
      set: colour !== null,
    },
  ];
}

/** Presets after the logo's suggestions; the first is the fotosho indigo, used with no colour. */
export const PRESETS = [DEFAULT_BRAND, "#C8102E", "#1D4ED8", "#F5C400", "#111827"] as const;

/** Up to two colours from the logo, then presets, five in all, plus the current colour if new. */
export function swatches(suggested: readonly string[], current: string | null): string[] {
  const list = [...new Set([...suggested.slice(0, 2), ...PRESETS].map((value) => value.toUpperCase()))].slice(0, 5);
  const live = normalizeHex(current);
  if (live && !list.includes(live)) list.push(live);
  return list;
}

/** The line above the swatches. */
export function swatchLabel(suggestedCount: number): string {
  if (suggestedCount >= 2) return "The first two are suggested from your logo, then presets";
  if (suggestedCount === 1) return "The first is suggested from your logo, then presets";
  return "Presets, or enter any hex colour";
}

export interface ColourCheck {
  /** "6.7:1" to one decimal; a failing ratio is cut, not rounded, so 4.47:1 never reads as 4.5:1. */
  ratio: string;
  readable: boolean;
  /** "white" or "near-black". */
  textColour: "white" | "near-black";
  /** What follows "Text on it will be <textColour> on this colour". */
  note: string;
  /** Whether no colour is saved or typed, so the fotosho indigo is used. */
  isDefault: boolean;
}

/** The readability check of a brand colour (WCAG contrast of the text runners would read on it). */
export function colourCheck(color: string | null): ColourCheck {
  const live = normalizeHex(color);
  const theme = brandTheme(live);
  const note = !live
    ? " (the fotosho indigo, used when no colour is set)."
    : theme.readable
      ? "."
      : `, below the ${READABLE_RATIO}:1 needed for readable text. Pick a darker or lighter colour.`;
  return {
    ratio: `${(theme.readable ? theme.ratio : Math.floor(theme.ratio * 10) / 10).toFixed(1)}:1`,
    readable: theme.readable,
    textColour: theme.lightText ? "white" : "near-black",
    note,
    isDefault: live === null,
  };
}
