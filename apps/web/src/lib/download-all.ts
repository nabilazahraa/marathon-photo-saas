/**
 * P6-068: "Download all" for a runner's own photos. Pure, so it is tested without a browser.
 *
 * The browser saves the photos one after another. Each photo gets its own link from the API
 * just before it is saved (the API checks ownership and records each one, and a link lives two
 * minutes), so nothing is asked for in bulk and one refusal does not stop the others. A browser
 * never says that a file was saved, so the words here only claim that downloads started.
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
/** This many links in a row without an answer means the connection is down. */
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

/** What happened, in plain words. */
export function describeRun(result: RunResult): { text: string; error: boolean } {
  const started = result.started.length;
  const total = started + result.failed.length + result.gone.length + result.left.length;
  const said: string[] = [];
  if (result.early === "ended") said.push(`Your sign-in ended after ${started} of ${total}. Sign in again to get the rest.`);
  else if (result.early === "closed") said.push(`This gallery closed after ${started} of ${total}, so the rest can no longer be downloaded.`);
  else if (result.early === "stopped") said.push(`Stopped. ${started} of ${total} downloads started.`);
  else if (result.early === "offline") said.push(`We lost the connection. ${started} of ${total} downloads started.`);
  else if (result.failed.length + result.gone.length > 0) said.push(`${started} of ${total} downloads started.`);
  else {
    said.push(
      total === 1
        ? "The download has started. Look in your downloads folder."
        : `All the downloads have started (${total}). Look in your downloads folder; large photos can take a few minutes.`,
    );
  }
  if (result.failed.length > 0 && result.early !== "offline") said.push(`${photos(result.failed.length)} didn’t download.`);
  if (result.gone.length > 0) said.push(`${photos(result.gone.length)} ${result.gone.length === 1 ? "is" : "are"} no longer available to you.`);
  // Chrome lets the first file through and holds the others until the person allows them, and
  // the page is never told, so it has to say this whenever several were started.
  if (started > 1) said.push("If only the first photo arrived, your browser held the others back. Allow multiple downloads for this site, then press the button again.");
  const error = result.failed.length + result.gone.length > 0 || (result.early !== null && result.early !== "stopped");
  return { text: said.join(" "), error };
}

/** The button that carries on, or null when there is nothing it could do. */
export function carryOnLabel(result: RunResult): string | null {
  if (result.early === "ended" || result.early === "closed") return null;
  const count = unfinished(result).length;
  if (count === 0) return null;
  return result.early === null ? `Try again (${count})` : `Download the rest (${count})`;
}

export function describeListFailure(why: Extract<ListResult, { ok: false }>["why"]): string {
  if (why === "ended") return "Your sign-in has ended. Sign in again to download your photos.";
  if (why === "closed") return "This gallery is closed, so downloads are no longer available.";
  if (why === "other_event") return "You are now signed in to a different event. Reload the page to see its photos.";
  return "We couldn’t get the full list of your photos just now. Nothing was downloaded. Try again.";
}
