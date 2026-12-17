/**
 * P6-032: the staff event Face search page from the approved round 28 boards
 * (StaffEventFace-l8bw, StaffEventFaceOn-o10u, StaffEventFaceStates-d2v6). Display only: the
 * page reads the same face settings and sends the same four intents as before (P4-004 part 2,
 * lib/face-attestation.ts). Every sentence here follows the API and worker rules:
 *   - face search is off for each event until an owner or admin confirms the statement;
 *   - a photo is scanned when it passes checks with face search on (worker/pipeline.py);
 *     pausing runner selfie search does not stop scanning (worker/face_indexing.py);
 *   - event face data is deleted when the gallery closes (event archived) or 90 days after the
 *     event start, or after the first confirmation when the event has no start time
 *     (migration 0019 event_face_data_state);
 *   - the selfie itself is never stored (face/image.py); strong matches show straight away
 *     with no staff review (owner decision, 7 December 2026).
 * Board numbers are samples: only counts and dates the API returns are shown.
 */

import { FACE_ATTESTATION_VERSION } from "./face-attestation.ts";

/** The API's FaceSettingsView (apps/api schemas_privacy_staff.py). */
export interface FaceSettings {
  indexingEnabled: boolean;
  searchEnabled: boolean;
  attested: boolean;
  attestedAt: string | null;
  attestationVersion: string | null;
  turnedOffBefore: boolean;
  deleteAfter: string | null;
  deletionRequested: boolean;
  deletionConfirmed: boolean;
  canTurnOn: boolean;
  currentAttestationVersion: string;
}

export type FaceMode =
  | { kind: "on" }
  | { kind: "offer" }
  | { kind: "closed"; reason: "turned-off" | "wording" | "unavailable" };

/** Which of the three page shapes to draw; the same decision the page made before. */
export function faceMode(face: FaceSettings): FaceMode {
  if (face.indexingEnabled) return { kind: "on" };
  const wordingCurrent = face.currentAttestationVersion === FACE_ATTESTATION_VERSION;
  if (face.canTurnOn && wordingCurrent) return { kind: "offer" };
  if (face.turnedOffBefore || face.deletionRequested) return { kind: "closed", reason: "turned-off" };
  if (!wordingCurrent) return { kind: "closed", reason: "wording" };
  return { kind: "closed", reason: "unavailable" };
}

export const CLOSED_TEXT: Record<"turned-off" | "wording" | "unavailable", string> = {
  "turned-off":
    "Face search was turned off for this event and its face data is being deleted. It cannot be turned on again.",
  wording: "The confirmation statement has changed. Refresh the page to see the current wording.",
  unavailable:
    "Face search is not available for this event, for example because its gallery is closed or the 90-day face data period has passed.",
};

const DAY_MS = 24 * 60 * 60 * 1000;
const RETENTION_DAYS = 90;

function zone(timeZone: string): string {
  try {
    new Intl.DateTimeFormat("en-GB", { timeZone });
    return timeZone;
  } catch {
    return "UTC";
  }
}

/** "13 Mar 2027" in the event's time zone. */
export function day(value: string | null, timeZone = "UTC"): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: zone(timeZone) }).format(date);
}

/** "10 Dec" in the event's time zone. */
export function shortDay(value: string | null, timeZone = "UTC"): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: zone(timeZone) }).format(date);
}

/** The calendar date (y, m, d) an instant falls on in a time zone, as a UTC day number. */
function calendarDay(at: Date, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "numeric", day: "numeric", timeZone: zone(timeZone) }).formatToParts(at);
  const get = (type: string) => Number(parts.find((part) => part.type === type)?.value);
  return Date.UTC(get("year"), get("month") - 1, get("day")) / DAY_MS;
}

/**
 * "Today", "Tomorrow" or "In N days", counted in calendar days in the event's time zone so it
 * agrees with the date shown beside it; null when there is no deadline or it has passed.
 */
export function daysLeft(deleteAfter: string | null, now: Date, timeZone = "UTC"): string | null {
  if (!deleteAfter) return null;
  const end = new Date(deleteAfter);
  if (Number.isNaN(end.getTime()) || end.getTime() <= now.getTime()) return null;
  const days = calendarDay(end, timeZone) - calendarDay(now, timeZone);
  if (days <= 0) return "Today";
  return days === 1 ? "Tomorrow" : `In ${days} days`;
}

/**
 * The deadline turning it on today would give: the API's own date when it has one, otherwise
 * the event start plus 90 days (the rule in migration 0019). Null when the event has no start
 * time: then the 90 days run from the first confirmation.
 */
export function wouldDeleteBy(face: FaceSettings, startsAt: string | null): string | null {
  if (face.deleteAfter) return face.deleteAfter;
  if (!startsAt) return null;
  const start = new Date(startsAt);
  if (Number.isNaN(start.getTime())) return null;
  // Postgres adds interval '90 days' as calendar days in the session time zone. The API sets
  // no session time zone (nor does infra/), so the server default applies, UTC on RDS; in
  // UTC calendar days and 24-hour days are the same, and setUTCDate adds calendar days.
  const end = new Date(start.getTime());
  end.setUTCDate(end.getUTCDate() + RETENTION_DAYS);
  return end.toISOString();
}

/** How the 90 days are counted for this event. */
export function deletionRule(startsAt: string | null): string {
  return startsAt
    ? "When the gallery closes or 90 days after race day, whichever comes first."
    : "When the gallery closes or 90 days after face search was first turned on, whichever comes first.";
}

export interface StandCell {
  n: string;
  what: string;
  then: string;
  key?: boolean;
}

export interface Standing {
  cells: StandCell[];
  /** The last, quieter cell: what happens to photos. */
  photos: string[];
}

/** Where face search stands: the strip at the top of the page. */
export function standing(
  face: FaceSettings,
  mode: FaceMode,
  input: { startsAt: string | null; timeZone: string; now: Date; acceptedPhotos: number | null },
): Standing {
  const { startsAt, timeZone, now, acceptedPhotos } = input;
  if (mode.kind === "on") {
    const left = daysLeft(face.deleteAfter, now, timeZone);
    return {
      cells: [
        {
          n: "On",
          what: "Face search",
          then: `Confirmed on ${day(face.attestedAt, timeZone)}, statement ${face.attestationVersion ?? "—"}.`,
          key: true,
        },
        face.searchEnabled
          ? { n: "Open", what: "Runner selfie search", then: "Runners can find their photos with a selfie." }
          : { n: "Paused", what: "Runner selfie search", then: "Runners can’t search with a selfie until you reopen it." },
        {
          n: day(face.deleteAfter, timeZone),
          what: "Face data deleted by",
          then: left ? `${left}, or sooner when the gallery closes.` : "Or sooner when the gallery closes.",
        },
      ],
      photos: ["Photos are scanned as they pass checks."],
    };
  }
  if (mode.kind === "offer") {
    const by = wouldDeleteBy(face, startsAt);
    const photos: string[] = [];
    if (acceptedPhotos !== null && acceptedPhotos > 0) {
      photos.push(
        acceptedPhotos === 1
          ? "1 photo has already passed checks and won’t be scanned."
          : `${acceptedPhotos.toLocaleString("en-GB")} photos have already passed checks and won’t be scanned.`,
      );
      photos.push("Only photos that pass checks after you turn it on are scanned.");
    } else if (acceptedPhotos === 0) {
      photos.push("No photos have passed checks yet. Turn it on now and every photo that passes checks is scanned.");
    } else {
      photos.push("Only photos that pass checks after you turn it on are scanned.");
    }
    return {
      cells: [
        {
          n: "Off",
          what: "Runners find photos by bib only",
          then: "Face search stays off until you confirm the statement below.",
          key: true,
        },
        by
          ? {
              n: day(by, timeZone),
              what: "Face data would be deleted by",
              then: face.deleteAfter
                ? "At the latest, or sooner when the gallery closes."
                : "90 days after race day, or sooner when the gallery closes.",
            }
          : {
              n: "90 days",
              what: "Face data would be kept for at most",
              then: "From when you turn it on, or less when the gallery closes.",
            },
      ],
      photos,
    };
  }
  return {
    cells: [
      {
        n: "Off",
        what: "Runners find photos by bib only",
        then: mode.reason === "turned-off" ? "Face search was turned off for this event." : "Face search can’t be turned on now.",
        key: true,
      },
    ],
    photos: ["No photos are scanned for faces."],
  };
}

export type StepState = "done" | "now" | "next" | "plan";

export interface Step {
  title: string;
  when: string;
  text: string;
  state: StepState;
}

/** The five steps of this event's face data, from confirming to deletion. */
export function lifecycle(
  face: FaceSettings,
  mode: FaceMode,
  input: { startsAt: string | null; timeZone: string },
): { title: string; steps: Step[] } {
  const { startsAt, timeZone } = input;
  const rule = deletionRule(startsAt);
  if (mode.kind === "on") {
    const open = face.searchEnabled;
    return {
      title: "This event’s face data, from on to deleted",
      steps: [
        {
          title: "Confirmed",
          when: day(face.attestedAt, timeZone),
          text: `Statement ${face.attestationVersion ?? "—"}, on behalf of the organizer.`,
          state: "done",
        },
        {
          title: "Photos are scanned",
          when: `Since ${shortDay(face.attestedAt, timeZone)}`,
          text: "Each photo that has passed checks since then.",
          state: "now",
        },
        {
          title: "Runner opts in",
          when: open ? "Now" : "Paused",
          text: open
            ? "Each uploads a selfie and agrees twice: to enrol it, and to search. The picture isn’t kept."
            : "Runners can’t search with a selfie until you reopen it.",
          state: open ? "now" : "next",
        },
        {
          title: "Matches show",
          when: open ? "Now" : "No new matches",
          // Paused: searches stop, so nothing new is found. Whether matches already found stay
          // shown is an open owner question, so neither is claimed.
          text: open
            ? "Strong matches appear in their gallery straight away; weak ones are dropped."
            : "Selfie search is paused, so no new matches are found.",
          state: open ? "now" : "next",
        },
        { title: "Face data is deleted", when: `By ${day(face.deleteAfter, timeZone)}`, text: rule, state: "next" },
      ],
    };
  }
  const by = wouldDeleteBy(face, startsAt);
  return {
    title: "If you turn it on today",
    steps: [
      {
        title: "You confirm",
        when: "When you turn it on",
        text: "The statement below, for this event, on behalf of the organizer.",
        state: "plan",
      },
      {
        title: "Photos are scanned",
        when: "From then on",
        text: "Each photo that passes checks from then on is scanned for faces. Earlier ones aren’t.",
        state: "plan",
      },
      {
        title: "Runner opts in",
        when: "When a runner chooses",
        text: "They upload a selfie and agree twice: to enrol it, and to search. The picture isn’t kept, only a face template.",
        state: "plan",
      },
      {
        title: "Matches show",
        when: "Straight away",
        text: "Strong matches appear in the runner’s gallery; weak ones are dropped. No staff review.",
        state: "plan",
      },
      {
        title: "Face data is deleted",
        when: by ? `By ${day(by, timeZone)}` : "Within 90 days",
        text: rule,
        state: "plan",
      },
    ],
  };
}

/**
 * What runners agree to: the recorded consent wording on the runner's own page
 * (app/events/[eventId]/me/face/SelfiePanel.tsx). A test keeps the two the same.
 */
export const RUNNER_CONSENTS: readonly { title: string; body: string }[] = [
  {
    title: "Enrol my selfie",
    body:
      "We use your selfie to create a face template for this event only. The picture itself is " +
      "not kept. The template is deleted when you withdraw, when the gallery closes or 90 days " +
      "after the event, whichever comes first. You can enrol one selfie per registration.",
  },
  {
    title: "Search event photos with my face",
    body:
      "We compare your enrolled face with this event's photos. Strong matches appear in your " +
      "gallery straight away; weak matches are dropped. Every search is recorded. You can " +
      "withdraw at any time, which hides your face matches and deletes your face template.",
  },
];

/**
 * What each switch does. Pausing says only what the code does today: selfie search stops and
 * scanning goes on. Whether pausing also hides photos already found by face is an open owner
 * question (the board's New item), so it is not claimed.
 */
export const SWITCHES: readonly { title: string; text: string }[] = [
  { title: "Off by default", text: "Face search stays off for each event until an owner or admin confirms the statement." },
  {
    title: "Scanning",
    text: "A photo is scanned when it passes checks with face search on. Turning it on later doesn’t scan photos already checked.",
  },
  { title: "Pausing", text: "Stops runners searching with a selfie until you reopen it. Photos that pass checks meanwhile are still scanned." },
  { title: "Turning it off", text: "Deletes all this event’s face data. It can’t be turned on again for this event." },
];

/** The existing turn-off confirmation, now in a box on the page. */
export const TURN_OFF_CONFIRM = {
  title: "Turn face search off?",
  body: "Turn face search off for this event? All its face data will be deleted and face search cannot be turned on again for this event.",
  confirmLabel: "Turn off and delete",
} as const;
