/**
 * P6-068: "Download all" for a runner's own photos. Pure, so it is tested without a browser.
 *
 * The browser saves the photos one after another. Each photo gets its own link from the API
 * just before it is saved (the API checks ownership and records each one, and a link lives two
 * minutes), so nothing is asked for in bulk and one refusal does not stop the others. A browser
 * never says that a file was saved, or even that it took the link, so the words here only say
 * that photos are on their way and ask the runner to keep the page open.
 */

/** Why there is no link: signed out, gallery closed, not the runner's any more, or no answer. */
export type DownloadRefusal = "ended" | "closed" | "gone" | "failed";
export type LinkResult = { ok: true; url: string } | { ok: false; why: DownloadRefusal };
export type ListResult =
  | { ok: true; photoIds: string[] }
  | { ok: false; why: "ended" | "closed" | "other_event" | "failed" };

/** Why a run ended before its last photo. */
export type EarlyEnd = "ended" | "closed" | "stopped" | "offline";

export interface RunResult {
  /** Handed to the browser. */
  started: string[];
  /** No link, or the link did not work: worth another try. */
  failed: string[];
  /** Refused as not the runner's (refunded, deleted or no longer matched): retrying cannot help. */
  gone: string[];
  /** Never tried, because the run ended early. */
  left: string[];
  early: EarlyEnd | null;
}

/** Fewer than this and the photo's own Download button is enough. */
export const DOWNLOAD_ALL_MIN = 2;

/** iPhone and iPad, where every browser is Safari underneath. Several downloads in a row are not
 * known to work there, so they keep one Download button per photo. An iPad calls itself a Mac. */
export function oneAtATime({ userAgent, maxTouchPoints }: { userAgent: string; maxTouchPoints: number }): boolean {
  return /iPhone|iPad|iPod/.test(userAgent) || (userAgent.includes("Macintosh") && maxTouchPoints > 1);
}
/** After this many links in a row without an answer, a run stops asking. */
const OFFLINE_AFTER = 3;

/** A browser takes about six files at a time from one place and queues the rest, and a queued
 * link can run out on a slow connection (it then counts as failed): start six quickly, then
 * slow down. */
export function gapBefore(index: number): number {
  if (index === 0) return 0;
  return index < 6 ? 1_000 : 3_000;
}

export interface RunOptions {
  photoIds: readonly string[];
  link: (photoId: string) => Promise<LinkResult>;
  /** Hand the link to the browser. */
  save: (photoId: string, url: string) => void;
  wait: (ms: number) => Promise<void>;
  stopped: () => boolean;
  /** Called before each photo with its place in the run, from 1. */
  progress: (position: number) => void;
}

export async function runDownloads({ photoIds, link, save, wait, stopped, progress }: RunOptions): Promise<RunResult> {
  const result: RunResult = { started: [], failed: [], gone: [], left: [], early: null };
  let silent = 0;
  const end = (early: EarlyEnd, from: number): RunResult => ({ ...result, early, left: photoIds.slice(from) });
  for (const [index, photoId] of photoIds.entries()) {
    if (index > 0) await wait(gapBefore(index));
    if (stopped()) return end("stopped", index);
    progress(index + 1);
    const got = await link(photoId).catch((): LinkResult => ({ ok: false, why: "failed" }));
    if (stopped()) return end("stopped", index);
    if (got.ok) {
      silent = 0;
      save(photoId, got.url);
      result.started.push(photoId);
    } else if (got.why === "ended" || got.why === "closed") {
      return end(got.why, index);
    } else if (got.why === "gone") {
      silent = 0;
      result.gone.push(photoId);
    } else {
      silent += 1;
      result.failed.push(photoId);
      if (silent >= OFFLINE_AFTER && index + 1 < photoIds.length) return end("offline", index + 1);
    }
  }
  return result;
}

/** A download that started and then turned out to be an error page counts as failed, also when
 * an earlier run started it. */
export function withLateFailures(result: RunResult, late: readonly string[]): RunResult {
  const extra = [...new Set(late)].filter((id) => !result.failed.includes(id));
  if (extra.length === 0) return result;
  return { ...result, started: result.started.filter((id) => !extra.includes(id)), failed: [...result.failed, ...extra] };
}

/** What "Try again" and "Download the rest" run over. */
export function unfinished(result: RunResult): string[] {
  return [...result.failed, ...result.left];
}

function photos(count: number): string {
  return count === 1 ? "1 photo" : `${count} photos`;
}

// The API answers the same (401) when a sign-in runs out and when the organizer closes the gallery.
const ENDED = "Your sign-in has ended. Reload the page to sign in again. If you can’t, the organizer has closed the gallery.";
const CLOSED = "This gallery has closed, so no more photos can be downloaded.";
// A page that was open while fotosho was updated can ask for nothing until it is loaded again.
const RELOAD = "If that doesn’t help, reload the page.";

/** The button that starts from the first photo again, offered after every run. */
export const DOWNLOAD_AGAIN = "Download all again";

/** What happened, in plain words. */
export function describeRun(result: RunResult): { text: string; error: boolean } {
  const { started: { length: started }, failed: { length: failed }, gone: { length: gone }, left, early } = result;
  const total = started + failed + gone + left.length;
  const said: string[] = [];
  if (early === "stopped") said.push("Stopped.");
  if (started === 0) said.push("No photos were downloaded.");
  else {
    const which = started < total ? `${started} of ${photos(total)} ${started === 1 ? "is" : "are"}` : started === 1 ? "Your photo is" : `All ${total} photos are`;
    said.push(`${which} on ${started === 1 ? "its" : "their"} way to your downloads folder. Keep this page open until ${started === 1 ? "it is" : "they are"} there.`);
  }
  if (early === "ended") said.push(ENDED);
  else if (early === "closed") said.push(CLOSED);
  else if (early === "offline") said.push(`fotosho didn’t answer. Check your internet connection, then try again. ${RELOAD}`);
  else if (failed > 0 && failed < total) said.push(`${photos(failed)} didn’t download.`);
  if (gone > 0) said.push(`${photos(gone)} ${gone === 1 ? "is" : "are"} no longer available to you.`);
  // Chrome lets the first file through and holds the others until the person allows them, and
  // the page is never told, so it has to say this whenever several were started.
  if (started > 1 && early !== "ended" && early !== "closed") {
    said.push(`If only the first one arrives, your browser held the others back: allow multiple downloads for this site, then press “${DOWNLOAD_AGAIN}”.`);
  }
  return { text: said.join(" "), error: failed + gone > 0 || (early !== null && early !== "stopped") };
}

/** The button that carries on, or null when there is nothing it could do. */
export function carryOnLabel(result: RunResult): string | null {
  if (result.early === "ended" || result.early === "closed") return null;
  const count = unfinished(result).length;
  if (count === 0) return null;
  return result.early === null ? `Try again (${count})` : `Download the rest (${count})`;
}

/** Why there was no run at all. */
export function describeListFailure(why: Extract<ListResult, { ok: false }>["why"]): string {
  if (why === "ended") return ENDED;
  if (why === "closed") return CLOSED;
  if (why === "other_event") return "This browser is now signed in to a different event. To download these photos, reload the page and sign in again.";
  return `We couldn’t get the full list of your photos just now. Nothing was downloaded. Try again. ${RELOAD}`;
}

/** Why one photo's own Download button brought nothing. */
export function describeRefusal(why: DownloadRefusal): string {
  if (why === "ended") return ENDED;
  if (why === "closed") return CLOSED;
  return why === "gone" ? "This photo is no longer available to you." : `This photo didn’t download. Try again. ${RELOAD}`;
}
