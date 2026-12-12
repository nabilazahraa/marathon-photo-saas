/**
 * P6-008: pure helpers for the organizer dashboard (events list, event overview checklist
 * and photo pipeline). They only shape data the API already returned for this actor; the
 * API stays the authority for every count and permission.
 */
import type { OrganizerEvent } from "./types.ts";

export const EVENT_FILTERS = ["published", "draft", "archived"] as const;
export type EventFilter = (typeof EVENT_FILTERS)[number];

export const EVENT_FILTER_LABEL: Record<EventFilter, string> = {
  published: "Live",
  draft: "Drafts",
  archived: "Archived",
};

export function eventFilter(value: unknown): EventFilter | null {
  return typeof value === "string" && (EVENT_FILTERS as readonly string[]).includes(value)
    ? (value as EventFilter)
    : null;
}

/** A search term from the query string: trimmed, at most 100 characters, or null. */
export function searchTerm(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const term = value.trim().slice(0, 100);
  return term ? term : null;
}

export function countByStatus(events: OrganizerEvent[]): Record<EventFilter, number> {
  const counts: Record<EventFilter, number> = { published: 0, draft: 0, archived: 0 };
  for (const event of events) {
    if (event.status in counts) counts[event.status as EventFilter] += 1;
  }
  return counts;
}

export function filterEvents(events: OrganizerEvent[], status: EventFilter | null, term: string | null): OrganizerEvent[] {
  const needle = term?.toLocaleLowerCase("en-GB") ?? null;
  return events.filter((event) => {
    if (status && event.status !== status) return false;
    if (!needle) return true;
    return [event.name, event.slug, event.locationLabel ?? ""].some((field) =>
      field.toLocaleLowerCase("en-GB").includes(needle),
    );
  });
}

/** The soonest published or draft event that has not started yet, if any. */
export function nextUpcoming(events: OrganizerEvent[], now: Date): OrganizerEvent | null {
  let best: OrganizerEvent | null = null;
  for (const event of events) {
    if (event.status === "archived" || !event.startsAt) continue;
    const starts = Date.parse(event.startsAt);
    if (Number.isNaN(starts) || starts < now.getTime()) continue;
    if (!best || starts < Date.parse(best.startsAt as string)) best = event;
  }
  return best;
}

export interface NextStep {
  label: string;
  /** Path below the event, or "" for its overview. */
  path: string;
}

/** What an events-list row suggests next, from the event's own fields only. */
export function eventNextStep(event: OrganizerEvent, canManage: boolean): NextStep {
  if (event.status === "archived") return { label: "Gallery closed", path: "" };
  if (event.status === "published") return { label: "Live: open the event", path: "" };
  if (!canManage) return { label: "Draft: not public yet", path: "" };
  if (!event.startsAt) return { label: "Set the start date", path: "details" };
  return { label: "Finish setup and publish", path: "" };
}

export interface ChecklistInput {
  event: OrganizerEvent;
  /** Null when this actor cannot see the item; it is then left out of the checklist. */
  activeRaces: number | null;
  checkpoints: number | null;
  rosterHasRunners: boolean | null;
  photographers: number | null;
  prices: number | null;
}

export interface ChecklistStep {
  key: string;
  title: string;
  detail: string;
  done: boolean;
  optional?: boolean;
  action: string;
  path: string;
}

export function setupChecklist(input: ChecklistInput): ChecklistStep[] {
  const { event } = input;
  const steps: ChecklistStep[] = [
    {
      key: "details",
      title: "Event details",
      detail: "Name, start date and time, and timezone",
      done: event.startsAt !== null,
      action: "Edit",
      path: "details",
    },
  ];
  if (input.activeRaces !== null && input.checkpoints !== null) {
    steps.push({
      key: "races",
      title: "Races and checkpoints",
      detail: "At least one race with a checkpoint",
      done: input.activeRaces > 0 && input.checkpoints > 0,
      action: "Add races",
      path: "races",
    });
  }
  if (input.rosterHasRunners !== null) {
    steps.push({
      key: "roster",
      title: "Roster",
      detail: "Import the runners CSV so runners can sign in with their email",
      done: input.rosterHasRunners,
      action: "Import CSV",
      path: "roster",
    });
  }
  if (input.photographers !== null) {
    steps.push({
      key: "photographers",
      title: "Photographers",
      detail: "Assign the staff who will upload",
      done: input.photographers > 0,
      action: "Assign",
      path: "staff",
    });
  }
  if (input.prices !== null) {
    const free = event.galleryMode === "free";
    steps.push({
      key: "prices",
      title: "Prices or free gallery",
      detail: "Set photo prices, or switch the gallery to free",
      done: free || input.prices > 0,
      action: "Set prices",
      path: free ? "gallery-mode" : "pricing",
    });
  }
  steps.push({
    key: "branding",
    title: "Branding",
    detail: "Logo, cover image and brand colour (optional)",
    done: event.hasLogo || event.hasCover || event.brandPrimaryColor !== null,
    optional: true,
    action: "Upload",
    path: "details",
  });
  return steps;
}

export interface PipelineCounts {
  publishedCount: number;
  processingCount: number;
  validationPendingCount: number;
  failedCount: number;
}

export interface PipelineSegment {
  key: "published" | "processing" | "validating" | "failed";
  label: string;
  count: number;
  /** Share of the bar, 0 to 100, rounded to one decimal. */
  percent: number;
}

export function pipelineSegments(progress: PipelineCounts): PipelineSegment[] {
  const parts: [PipelineSegment["key"], string, number][] = [
    ["published", "Published", progress.publishedCount],
    ["processing", "Processing", progress.processingCount],
    ["validating", "Validating", progress.validationPendingCount],
    ["failed", "Failed", progress.failedCount],
  ];
  const total = parts.reduce((sum, [, , count]) => sum + Math.max(0, count), 0);
  return parts.map(([key, label, count]) => ({
    key,
    label,
    count,
    percent: total === 0 ? 0 : Math.round((Math.max(0, count) / total) * 1000) / 10,
  }));
}

/**
 * Matches still waiting for a staff decision on the first page of the match list (which
 * also returns decided matches). With more pages the figure is a floor, shown as "N+".
 */
export function pendingReviewCount(
  items: { decision: string; isActive: boolean }[],
  more: boolean,
): { pending: number; label: string } {
  const pending = items.filter((match) => match.decision === "candidate" && match.isActive).length;
  return { pending, label: more ? `${pending}+` : String(pending) };
}

/** A money total for a tile: "PKR 923,000" (pence/paisa shown only when not zero). */
export function formatMoneyShort(minor: string, currency: string): string {
  const value = BigInt(minor);
  const negative = value < 0n;
  const abs = negative ? -value : value;
  const whole = (abs / 100n).toLocaleString("en-GB");
  const cents = abs % 100n;
  return `${negative ? "-" : ""}${currency} ${whole}${cents === 0n ? "" : `.${cents.toString().padStart(2, "0")}`}`;
}
