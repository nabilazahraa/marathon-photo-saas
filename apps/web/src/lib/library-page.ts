import { FormError } from "./forms.ts";
import { parseUuid } from "./ids.ts";

/**
 * P6-026: pure helpers for the round 22 photo library (StaffEventLibrary* boards). The page
 * component and its client part share them; nothing here calls the API.
 */

/** Owner decision for round 22: 48 photos a page, one thumbnail batch request (P6-014 limit). */
export const LIBRARY_PAGE_SIZE = 48;

export type LibraryStatus = "hidden" | "review" | "published";

/** The progress counts the head strip reads (a subset of the API's PipelineProgress). */
export interface StandCounts {
  acceptedPhotoCount: number;
  publishedCount: number;
  processingCount: number;
  processingFailedCount: number;
}

/**
 * Where the photos stand. The API counts only photos that are not deleted (deleted photos are
 * hidden by RLS), so "not published" is the accepted photos that are not published: hidden or
 * in review.
 */
export function standFigures(progress: StandCounts): {
  live: number;
  notPublished: number;
  processing: number;
  failed: number;
  accepted: number;
} {
  const n = (value: number) => (Number.isFinite(value) ? Math.max(0, Math.trunc(value)) : 0);
  const accepted = n(progress.acceptedPhotoCount);
  const live = n(progress.publishedCount);
  return {
    live,
    notPublished: Math.max(0, accepted - live),
    processing: n(progress.processingCount),
    failed: n(progress.processingFailedCount),
    accepted,
  };
}

export const count = (value: number): string => Math.max(0, value).toLocaleString("en-GB");

/** The line under the status tabs for the chosen status (none on All). */
export function tabNote(status: LibraryStatus | null): string | null {
  switch (status) {
    case "hidden":
      return "New photos arrive here. Runners don’t see them.";
    case "review":
      return "Set aside for a second look. Runners don’t see them.";
    case "published":
      return "Live: a runner matched to one can see it.";
    default:
      return null;
  }
}

/** The empty list: nothing at all, nothing in one status, or past the last page. */
export function emptyNote(status: LibraryStatus | null, paged: boolean): { title: string; body: string; upload: boolean; first: boolean } {
  if (paged) return { title: "No more photos", body: "You have reached the end of the list.", upload: false, first: true };
  if (status) {
    const name = status === "published" ? "published photos" : status === "review" ? "photos in review" : "hidden photos";
    return { title: `No ${name}`, body: "Try another status above.", upload: false, first: false };
  }
  return {
    title: "No photos yet",
    body: "Photos appear here once they are uploaded and pass the checks. They arrive hidden, ready for you to publish.",
    upload: true,
    first: false,
  };
}

function parts(iso: string, timeZone: string, options: Intl.DateTimeFormatOptions): Record<string, string> | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  let formatted: Intl.DateTimeFormatPart[];
  try {
    formatted = new Intl.DateTimeFormat("en-GB", { ...options, hourCycle: "h23", timeZone }).formatToParts(date);
  } catch {
    formatted = new Intl.DateTimeFormat("en-GB", { ...options, hourCycle: "h23", timeZone: "UTC" }).formatToParts(date);
  }
  return Object.fromEntries(formatted.map((part) => [part.type, part.value]));
}

/**
 * The times one photo shows, in the event's time zone (the worker reads camera time in that
 * zone). With no time from the camera: "No time" on the tile, "Not recorded by the camera" in
 * the details.
 */
export function photoTimes(capturedAt: string | null, timeZone: string): {
  tile: string;
  label: string;
  taken: string;
  alt: string;
} {
  const p = capturedAt
    ? parts(capturedAt, timeZone, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : null;
  if (!p) {
    return { tile: "No time", label: "photo with no time taken", taken: "Not recorded by the camera", alt: "Selected photo, no time taken" };
  }
  const time = `${p.hour}:${p.minute}:${p.second}`;
  return {
    tile: `${p.hour}:${p.minute}`,
    label: `photo taken ${p.day} ${p.month}, ${time}`,
    taken: `${p.day} ${p.month} ${p.year}, ${time}`,
    alt: `Selected photo, taken ${p.day} ${p.month} ${p.year} at ${time}`,
  };
}

/** "13 Dec 2026, 10:15" in the event's time zone. */
export function dayAndTime(iso: string | null, timeZone: string): string | null {
  const p = iso ? parts(iso, timeZone, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : null;
  return p ? `${p.day} ${p.month} ${p.year}, ${p.hour}:${p.minute}` : null;
}

/** "10:42" in the event's time zone: when the counts were read. */
export function clockTime(when: Date, timeZone: string): string {
  const p = parts(when.toISOString(), timeZone, { hour: "2-digit", minute: "2-digit" });
  return p ? `${p.hour}:${p.minute}` : "";
}

/** "12.6 MB" (decimal megabytes, as cameras and operating systems show them). */
export function formatSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "Unknown";
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000)).toLocaleString("en-GB")} KB`;
  return `${(bytes / 1_000_000).toLocaleString("en-GB", { maximumFractionDigits: 1 })} MB`;
}

/** "6,000 × 4,000 (24 megapixels)". */
export function formatPixels(width: number, height: number): string {
  if (!(width > 0) || !(height > 0)) return "Unknown";
  const mp = (width * height) / 1_000_000;
  const megapixels = mp.toLocaleString("en-GB", { maximumFractionDigits: 1 });
  return `${width.toLocaleString("en-GB")} × ${height.toLocaleString("en-GB")} (${megapixels} megapixels)`;
}

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);

/**
 * The action bar for the ticked photos. Only photos whose thumbnail came back count as ready
 * (owner decision for round 22); the rest are named and left out of Publish. When the previews
 * could not be loaded at all, the page can't tell which photos are ready, so Publish waits for
 * a refresh.
 */
export function toolbarState({
  selected,
  ready,
  previewsFailed,
}: {
  selected: number;
  ready: number;
  previewsFailed: boolean;
}): { publish: number; canPublish: boolean; note: string | null } {
  if (previewsFailed && selected > 0) {
    return {
      publish: 0,
      canPublish: false,
      note: "Without previews the page can’t tell which photos are ready, so Publish waits until you refresh.",
    };
  }
  if (selected === 0) {
    return { publish: 0, canPublish: false, note: "Tick photos to publish, hide or delete them, up to a page at a time." };
  }
  const left = selected - ready;
  if (ready === 0) return { publish: 0, canPublish: false, note: "None of these can be published yet: they have no preview." };
  if (left > 0) {
    return {
      publish: ready,
      canPublish: true,
      note: `${count(left)} ${plural(left, "has", "have")} no preview yet and ${plural(left, "is", "are")} left out of Publish. Only photos with a preview can go live.`,
    };
  }
  return { publish: ready, canPublish: true, note: null };
}

/**
 * Publish sends only the ticked photos that the page showed as ready (their ids travel in
 * hidden `readyId` fields). The API still refuses any photo whose previews are not ready.
 */
export function publishableIds(form: FormData, photoIds: readonly string[]): string[] {
  const ready = new Set<string>();
  for (const raw of form.getAll("readyId")) {
    const id = parseUuid(raw);
    if (id) ready.add(id);
  }
  const ids = photoIds.filter((id) => ready.has(id));
  if (ids.length === 0) throw new FormError("no ticked photo has a preview yet", "nothing_ready");
  return ids;
}

export interface ConfirmText {
  title: string;
  lead: string;
  points: string[];
  confirm: string;
  /** The tick box that deleting needs (the form's existing confirmDelete field). */
  check: string | null;
}

/**
 * What each action does to runners, as the API and worker do it: the participant gallery and
 * every download (bought or free) need the photo to be published; deleting tombstones the photo
 * everywhere and the worker's scheduled clean-up removes its files.
 */
export function confirmText(action: "hidden" | "review" | "delete", photos: number, published: number): ConfirmText | null {
  const them = plural(published, "it", "them");
  if (action === "hidden") {
    if (published === 0) return null;
    return {
      title: `Hide ${count(published)} published ${plural(published, "photo", "photos")}?`,
      lead: plural(photos, "Before it goes:", "Before they go:"),
      points: [
        `Runners stop seeing ${them}, including runners matched to ${them}.`,
        `Runners who already have ${them}, bought or free, can’t download ${them} until you publish ${them} again.`,
        `Nothing is deleted. You can publish ${them} again at any time.`,
      ],
      confirm: `Hide ${count(photos)} ${plural(photos, "photo", "photos")}`,
      check: null,
    };
  }
  if (action === "review") {
    if (published === 0) return null;
    return {
      title: `Move ${count(published)} published ${plural(published, "photo", "photos")} to review?`,
      lead: plural(photos, "Before it goes:", "Before they go:"),
      points: [
        `Runners stop seeing ${them} while ${plural(published, "it is", "they are")} in review.`,
        `Runners who already have ${them}, bought or free, can’t download ${them} until you publish ${them} again.`,
      ],
      confirm: `Move ${count(photos)} to review`,
      check: null,
    };
  }
  const these = plural(photos, "this photo", "these photos");
  return {
    title: `Delete ${count(photos)} ${plural(photos, "photo", "photos")} for good?`,
    lead: "Deleting is permanent:",
    points: [
      `${plural(photos, "It disappears", "They disappear")} from this library, match review and runners’ galleries.`,
      `Runners who had ${plural(photos, "it", "them")}, bought or free, lose ${plural(photos, "it", "them")}.`,
      `${plural(photos, "Its", "Their")} files are removed by the clean-up job, within 24 hours while its schedule is on.`,
      "This can’t be undone.",
    ],
    confirm: `Delete ${count(photos)} ${plural(photos, "photo", "photos")}`,
    check: `I understand ${these} will be deleted for good`,
  };
}

/** The actions in the details panel: only those that change something. */
export function detailActions(status: LibraryStatus, ready: boolean): Array<"published" | "review" | "hidden"> {
  const out: Array<"published" | "review" | "hidden"> = [];
  if (status !== "published" && ready) out.push("published");
  if (status !== "hidden") out.push("hidden");
  if (status !== "review") out.push("review");
  return out;
}

/** "Photos 1 to 48", from the page number carried in the URL; null when it is unknown. */
export function pageRange(pageNumber: number | null, shown: number): string | null {
  if (pageNumber === null || shown <= 0) return null;
  const first = (pageNumber - 1) * LIBRARY_PAGE_SIZE + 1;
  return `Photos ${count(first)} to ${count(first + shown - 1)}`;
}

/** The page number in the URL: 1 without a cursor, a whole number of 2 or more with one. */
export function parsePageNumber(value: unknown, hasCursor: boolean): number | null {
  if (!hasCursor) return 1;
  if (typeof value !== "string" || !/^[1-9][0-9]{0,5}$/.test(value)) return null;
  const n = Number(value);
  return n >= 2 ? n : null;
}

const STATUSES: readonly string[] = ["hidden", "review", "published"];

/**
 * The library's own address with a status, a cursor and a page number, each checked, so a
 * server action can send the reviewer back to the tab and page they were on.
 */
export function libraryHref(
  base: string,
  view: { status?: unknown; after?: unknown; page?: unknown },
): string {
  const q = new URLSearchParams();
  if (typeof view.status === "string" && STATUSES.includes(view.status)) q.set("status", view.status);
  const after = parseUuid(view.after);
  if (after) {
    q.set("after", after);
    const page = parsePageNumber(typeof view.page === "number" ? String(view.page) : view.page, true);
    if (page !== null) q.set("page", String(page));
  }
  const text = q.toString();
  return text ? `${base}?${text}` : base;
}
