/**
 * P6-020: pure helpers for the round 16 event overview (journey line, courses drawn to scale,
 * photos funnel). They only shape data the API already returned for this actor.
 */
import type { Race } from "./types.ts";

/** A distance in metres as kilometres: 21097 -> "21.1 km", 10000 -> "10 km", 0 -> "0 km". */
export function formatKm(metres: number): string {
  const km = Math.round(Math.max(0, metres) / 100) / 10;
  return `${km.toLocaleString("en-GB", { maximumFractionDigits: 1 })} km`;
}

/** The calendar day of an instant in a timezone, as days since 1970 (UTC midnight based). */
function dayNumber(instant: Date, timeZone: string): number {
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(instant);
  } catch {
    parts = new Intl.DateTimeFormat("en-CA", { timeZone: "UTC", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(instant);
  }
  const get = (type: string) => Number(parts.find((part) => part.type === type)?.value ?? "0");
  return Math.round(Date.UTC(get("year"), get("month") - 1, get("day")) / 86_400_000);
}

/** Whole calendar days from today to the event day, in the event's timezone (negative: past). */
export function daysUntil(iso: string, timeZone: string, now: Date): number {
  return dayNumber(new Date(iso), timeZone) - dayNumber(now, timeZone);
}

/** "today", "tomorrow", "in 16 days", "yesterday", "3 days ago". */
export function relativeDay(days: number): string {
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days === -1) return "yesterday";
  return days > 0 ? `in ${days} days` : `${-days} days ago`;
}

export type StageState = "done" | "now" | "next";

export interface JourneyStage {
  key: "setup" | "published" | "raceday" | "photos" | "closes";
  title: string;
  state: StageState;
  line: string;
  sub?: string;
  /** For the current set-up stage: how far its bar fills, 0 to 100. */
  fill?: number;
}

export interface JourneyInput {
  status: string;
  startsAt: string | null;
  publishedAt: string | null;
  timezoneName: string;
  /** Set-up steps this actor can see; null when the checklist is not shown to them. */
  steps: { done: number; total: number } | null;
  now: Date;
  formatDate: (iso: string, timeZone: string) => string;
}

/**
 * The event's journey from set-up to gallery close (round 16). A draft is setting up; a live
 * event is waiting for race day until the day comes, then its gallery is open; an archived
 * event has reached the finish.
 */
export function journeyStages(input: JourneyInput): JourneyStage[] {
  const { status, startsAt, publishedAt, timezoneName: tz, steps } = input;
  const archived = status === "archived";
  const live = status === "published";
  const days = startsAt ? daysUntil(startsAt, tz, input.now) : null;
  const raceDate = startsAt ? input.formatDate(startsAt, tz) : null;
  const racePassed = days !== null && days < 0;

  const setupLine = steps
    ? steps.done >= steps.total
      ? `All ${steps.total} steps done`
      : `${steps.done} of ${steps.total} steps done`
    : status === "draft"
      ? "In progress"
      : "Done";
  const setup: JourneyStage = {
    key: "setup",
    title: "Set up",
    state: status === "draft" ? "now" : "done",
    line: setupLine,
    ...(status === "draft" && steps && steps.total > 0 ? { fill: Math.round((steps.done / steps.total) * 100) } : {}),
  };

  const published: JourneyStage = {
    key: "published",
    title: "Published",
    state: live || archived ? "done" : "next",
    line: live || archived ? (publishedAt ? input.formatDate(publishedAt, tz) : "Done") : "Not yet",
  };

  const raceState: StageState = archived || (live && racePassed) ? "done" : live ? "now" : "next";
  const raceday: JourneyStage = {
    key: "raceday",
    title: "Race day",
    state: raceState,
    line: raceDate === null ? "Date not set" : archived ? raceDate : `${raceDate}, ${relativeDay(days as number)}`,
  };

  // A live event with no start date has nothing to wait for: its gallery is the current stage.
  const photosNow = live && (racePassed || days === null);
  const photos: JourneyStage = {
    key: "photos",
    title: "Photos and sales",
    state: archived ? "done" : photosNow ? "now" : "next",
    line: archived ? "Ended" : photosNow ? "Gallery open" : "After race day",
  };
  if (photosNow) raceday.state = days === null ? "next" : "done";

  const closes: JourneyStage = archived
    ? { key: "closes", title: "Gallery closes", state: "done", line: "Closed" }
    : {
        key: "closes",
        title: "Gallery closes",
        state: "next",
        line: "When you archive the event",
        sub: "Event face data is deleted then, or after 90 days",
      };
  return [setup, published, raceday, photos, closes];
}

export interface CourseMark {
  id: string;
  name: string;
  /** Position along the line, 0 to 100. */
  at: number;
  /** "5 km", or null when the course is spaced evenly. */
  km: string | null;
}

export interface Course {
  id: string;
  name: string;
  summary: string;
  marks: CourseMark[];
  /** True when some distance is missing, so the checkpoints are spaced evenly. */
  even: boolean;
  /**
   * P6-022 (round 18): true when two neighbouring checkpoints sit closer than STAGGER_GAP of
   * the line, so their labels take two rows (every second label goes above the line).
   */
  stagger: boolean;
}

/** Neighbouring marks closer than this share of the line (in %) put the labels on two rows. */
export const STAGGER_GAP = 12;

/** A race's checkpoints, drawn to scale when every distance is known, otherwise evenly. */
export function courseOf(race: Race): Course {
  const active = race.checkpoints
    .filter((cp) => cp.status === "active")
    .slice()
    .sort((a, b) => a.sortOrder - b.sortOrder);
  const cpCount = active.length;
  const known = active.every((cp) => cp.distanceM !== null && cp.distanceM >= 0);
  // Drawn to scale, the checkpoints go in distance order (course order breaks ties), so the first
  // and last labels sit at the ends of the line even when the stored order disagrees.
  const checkpoints = known
    ? active.slice().sort((a, b) => (a.distanceM as number) - (b.distanceM as number) || a.sortOrder - b.sortOrder)
    : active;
  const longest = known ? Math.max(0, ...checkpoints.map((cp) => cp.distanceM as number)) : 0;
  const total = race.distanceM !== null && race.distanceM > 0 ? Math.max(race.distanceM, longest) : longest;
  const even = cpCount > 0 && (!known || total <= 0);
  const marks = checkpoints.map((cp, index) => {
    const at = even
      ? cpCount === 1
        ? 0
        : (index / (cpCount - 1)) * 100
      : Math.min(100, Math.max(0, ((cp.distanceM as number) / total) * 100));
    return { id: cp.id, name: cp.name, at: Math.round(at * 100) / 100, km: even ? null : formatKm(cp.distanceM as number) };
  });
  const distance = race.distanceM !== null && race.distanceM > 0 ? formatKm(race.distanceM) : "Distance not set";
  const summary = cpCount === 0 ? distance : `${distance}, ${cpCount} ${cpCount === 1 ? "checkpoint" : "checkpoints"}`;
  const stagger = marks.some((mark, index) => index > 0 && mark.at - marks[index - 1]!.at < STAGGER_GAP);
  return { id: race.id, name: race.name, summary, marks, even, stagger };
}

export interface FunnelCounts {
  uploadedCount: number;
  uploadingCount: number;
  abandonedCount: number;
  acceptedPhotoCount: number;
  validationPendingCount: number;
  duplicateCount: number;
  rejectedCount: number;
  validationFailedCount: number;
  processingCount: number;
  processingFailedCount: number;
  publishedCount: number;
}

export interface FunnelRow {
  key: "uploaded" | "checked" | "live";
  name: string;
  count: number;
  /** Bar width against the widest row, 0 to 100. */
  width: number;
  note: string;
  /** Failed processing, shown in the error colour after the note. */
  alert?: string;
}

const n = (value: number) => Math.max(0, value).toLocaleString("en-GB");

/** The photos funnel (round 16): uploaded, passed checks, live for runners. */
export function photoFunnel(p: FunnelCounts): { rows: FunnelRow[]; livePercent: number } {
  const top = Math.max(p.uploadedCount, p.acceptedPhotoCount, p.publishedCount, 0);
  const width = (value: number) => (top === 0 ? 0 : Math.round((Math.max(0, value) / top) * 1000) / 10);
  const uploadNote = [
    p.uploadingCount > 0 ? `${n(p.uploadingCount)} still uploading` : "None still uploading",
    ...(p.abandonedCount > 0 ? [`${n(p.abandonedCount)} ${p.abandonedCount === 1 ? "upload" : "uploads"} abandoned`] : []),
  ].join(". ");
  const setAside = Math.max(0, p.duplicateCount) + Math.max(0, p.rejectedCount) + Math.max(0, p.validationFailedCount);
  const checkNote = [
    p.validationPendingCount > 0 ? `${n(p.validationPendingCount)} still being checked` : "None still being checked",
    ...(setAside > 0
      ? [`${n(setAside)} set aside: ${n(p.duplicateCount)} ${p.duplicateCount === 1 ? "duplicate" : "duplicates"}, ${n(p.rejectedCount)} rejected, ${n(p.validationFailedCount)} failed ${p.validationFailedCount === 1 ? "check" : "checks"}`]
      : []),
  ].join(". ");
  const rows: FunnelRow[] = [
    { key: "uploaded", name: "Uploaded", count: p.uploadedCount, width: width(p.uploadedCount), note: uploadNote },
    { key: "checked", name: "Passed checks", count: p.acceptedPhotoCount, width: width(p.acceptedPhotoCount), note: checkNote },
    {
      key: "live",
      name: "Live for runners",
      count: p.publishedCount,
      width: width(p.publishedCount),
      note: p.processingCount > 0 ? `${n(p.processingCount)} processing now.` : "None processing now.",
      ...(p.processingFailedCount > 0 ? { alert: `${n(p.processingFailedCount)} failed processing` } : {}),
    },
  ];
  return { rows, livePercent: top === 0 ? 0 : Math.round((Math.max(0, p.publishedCount) / top) * 100) };
}
