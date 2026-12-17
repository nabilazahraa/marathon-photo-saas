/**
 * P6-022: pure helpers for the round 18 races and checkpoints page. They only shape the races
 * the API already returned; the course drawing itself is courseOf in event-overview.ts.
 */
import { formatKm } from "./event-overview.ts";
import type { Checkpoint, Race } from "./types.ts";

/** The API's sort number limits (CheckpointCreate / RaceUpdate sort_order). */
export const SORT_MIN = -10_000;
export const SORT_MAX = 10_000;

/**
 * The sort number that puts a new checkpoint at the end of its race's list (owner decision,
 * round 18): one more than the highest stored number, archived checkpoints included. At the
 * limit it repeats the limit; the API breaks equal numbers by creation time, so it still lands
 * last.
 */
export function nextSortOrder(checkpoints: readonly Pick<Checkpoint, "sortOrder">[]): number {
  if (checkpoints.length === 0) return 0;
  const highest = Math.max(...checkpoints.map((cp) => cp.sortOrder));
  return Math.min(SORT_MAX, Math.max(SORT_MIN, highest + 1));
}

export interface CheckpointRow {
  id: string;
  name: string;
  /** Its place in the race's list, from 1 (archived rows keep their place). */
  position: number;
  /** "5 km", or "Not set". */
  at: string;
  /** "Start", "+5 km", "Not set", a warning, or "" for an archived row. */
  gap: string;
  /** Red: past the finish, or listed before a shorter distance. */
  warn: boolean;
  archived: boolean;
  distanceM: number | null;
  sortOrder: number;
  status: string;
}

/**
 * The checkpoint table in the order the API lists it (sort number, then creation). The gap is
 * measured from the active checkpoint above with a distance; it turns red only when the
 * checkpoint is past the race's finish or nearer the start than the one above.
 */
export function checkpointRows(race: Pick<Race, "distanceM" | "checkpoints">): CheckpointRow[] {
  const finish = race.distanceM !== null && race.distanceM > 0 ? race.distanceM : null;
  let previous: number | null = null;
  return race.checkpoints.map((cp, index) => {
    const archived = cp.status !== "active";
    let gap = "";
    let warn = false;
    if (!archived && cp.distanceM !== null) {
      const at = cp.distanceM;
      if (finish !== null && at > finish) {
        gap = `Past the ${formatKm(finish)} finish`;
        warn = true;
      } else if (previous !== null && at < previous) {
        gap = "Before the one above";
        warn = true;
      } else if (previous === null) {
        gap = at === 0 ? "Start" : `${formatKm(at)} in`;
      } else {
        gap = `+${formatKm(at - previous)}`;
      }
      previous = at;
    } else if (!archived) {
      gap = "Not set";
    }
    return {
      id: cp.id,
      name: cp.name,
      position: index + 1,
      at: cp.distanceM === null ? "Not set" : formatKm(cp.distanceM),
      gap,
      warn,
      archived,
      distanceM: cp.distanceM,
      sortOrder: cp.sortOrder,
      status: cp.status,
    };
  });
}

/** The race head facts: "21.1 km" or "Not set"; "5 active, 1 archived" or "None". */
export function raceFacts(race: Pick<Race, "distanceM" | "checkpoints">): { distance: string; checkpoints: string } {
  const active = race.checkpoints.filter((cp) => cp.status === "active").length;
  const archived = race.checkpoints.length - active;
  return {
    distance: race.distanceM !== null && race.distanceM > 0 ? formatKm(race.distanceM) : "Not set",
    checkpoints: race.checkpoints.length === 0 ? "None" : `${active} active${archived > 0 ? `, ${archived} archived` : ""}`,
  };
}

export interface RaceFix {
  raceId: string;
  text: string;
  action: string;
}

export interface RacesSummary {
  /** Active races. */
  races: number;
  /** Active checkpoints on active races. */
  activeCheckpoints: number;
  archivedRaces: number;
  /** What is not filled in yet on an active race: no distance, no active checkpoints. */
  fixes: RaceFix[];
}

export function racesSummary(races: readonly Race[]): RacesSummary {
  const active = races.filter((race) => race.status === "active");
  const fixes: RaceFix[] = [];
  let activeCheckpoints = 0;
  for (const race of active) {
    const count = race.checkpoints.filter((cp) => cp.status === "active").length;
    activeCheckpoints += count;
    if (race.distanceM === null || race.distanceM <= 0) fixes.push({ raceId: race.id, text: `${race.name} has no distance`, action: "Set it" });
    if (count === 0) {
      fixes.push({
        raceId: race.id,
        text: race.checkpoints.length === 0 ? `${race.name} has no checkpoints` : `${race.name} has no active checkpoints`,
        action: "Add one",
      });
    }
  }
  return { races: active.length, activeCheckpoints, archivedRaces: races.length - active.length, fixes };
}

/** The short code rule the API applies (schemas.SLUG): lowercase letters, digits, single hyphens. */
export const CODE_PATTERN = "[a-z0-9]+(-[a-z0-9]+)*";
export const CODE_BAD = "Use lowercase letters, digits and single hyphens, for example half-marathon.";
export const CODE_TAKEN = "Already used by a race in this event.";

/**
 * What is wrong with a short code being typed, checked against the codes on the page (a roster's
 * race_category matches a code in any case, so the check ignores case). Null when it is fine or
 * still empty; the API checks again when the form is sent.
 */
export function codeProblem(code: string, existing: readonly string[]): string | null {
  if (code === "") return null;
  if (!new RegExp(`^(?:${CODE_PATTERN})$`).test(code)) return CODE_BAD;
  const lower = code.toLowerCase();
  return existing.some((taken) => taken.toLowerCase() === lower) ? CODE_TAKEN : null;
}

/**
 * The read-back under a distance typed in metres: "10.5 km", or null when the field is empty or
 * not a whole number of metres.
 */
export function metresReadback(value: string): string | null {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  return formatKm(Number(trimmed));
}
