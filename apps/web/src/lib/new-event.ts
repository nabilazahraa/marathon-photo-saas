/**
 * P6-038: the staff New event page (round 34 boards StaffNewEvent-f4mw, StaffNewEventStates-et3r).
 * Pure helpers only; the server action, its validation and the field names stay in
 * app/dashboard/o/[orgId]/(org)/actions.ts.
 */

/** The overview's setup steps, word for word (lib/organizer-dashboard.ts setupChecklist). */
export const NEW_EVENT_STEPS: readonly { title: string; detail: string }[] = [
  { title: "Event details", detail: "Name, start date and time, and timezone" },
  { title: "Races and checkpoints", detail: "At least one race with a checkpoint" },
  { title: "Roster", detail: "Import the runners CSV so runners can sign in with their email" },
  { title: "Photographers", detail: "Assign the staff who will upload" },
  { title: "Prices or free gallery", detail: "Set photo prices, or switch the gallery to free" },
  { title: "Branding", detail: "Logo, cover image and brand colour (optional)" },
];

export const DEFAULT_TIMEZONE = "Asia/Karachi";

export const NOT_SCHEDULED = "Not scheduled. Add a start date before publishing.";

/** Shown instead of the start when the typed timezone is not one the server would accept. */
export const PICK_TIMEZONE = "Pick a timezone from the list to see what runners will see.";

const ZONE_SHAPE = /^(?:UTC|[A-Z][A-Za-z_-]*(?:\/[A-Z][A-Za-z0-9_+-]*)+)$/;

/**
 * Whether the browser knows this IANA timezone name. Intl's own list first; then any name Intl
 * accepts in IANA shape, because V8 lists some current names under their old ones
 * (Asia/Kolkata is listed as Asia/Calcutta). Lower-case names and UTC offsets are refused:
 * Intl takes them, the server's timezone list does not.
 */
export function knownTimezone(name: string, listed: readonly string[] = supportedZones()): boolean {
  const zone = name.trim();
  if (!zone) return false;
  if (listed.includes(zone)) return true;
  if (!ZONE_SHAPE.test(zone)) return false;
  try {
    new Intl.DateTimeFormat("en", { timeZone: zone });
    return true;
  } catch {
    return false;
  }
}

function supportedZones(): readonly string[] {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return [];
  }
}

/**
 * Shown under the "invalid" refusal. The browser already checks the required fields and the
 * web address name pattern, so a refusal is usually a timezone that is not in the list.
 */
export const INVALID_TIMEZONE_HINT =
  "This is usually a timezone that is not in the list. Pick a timezone from the list, for example Asia/Karachi.";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LOCAL = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$/;

/**
 * The start as runners will read it, from the form's own fields: the datetime-local value is
 * already in the event's timezone, so it is reworded, never converted. A timezone the server
 * would refuse is never echoed as if it were valid.
 */
export function startReadback(startsAt: string, timezone: string, known: (zone: string) => boolean = knownTimezone): string {
  const match = LOCAL.exec(startsAt.trim());
  if (!match) return NOT_SCHEDULED;
  const [, year, month, day, hour, minute] = match as unknown as [string, string, string, string, string, string];
  const monthName = MONTHS[Number(month) - 1];
  if (!monthName || Number(day) < 1 || Number(day) > 31 || Number(hour) > 23 || Number(minute) > 59) return NOT_SCHEDULED;
  const zone = timezone.trim();
  if (!known(zone)) return PICK_TIMEZONE;
  return `${Number(day)} ${monthName} ${year}, ${hour}:${minute} (${zone})`;
}
