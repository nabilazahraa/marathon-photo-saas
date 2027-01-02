import { oneAtATime } from "./download-all.ts";

/** Frames of this page whose photo may still wait in the browser's queue. */
const frames: HTMLIFrameElement[] = [];

/**
 * Opens a photo's link so that the browser saves it, in a hidden frame of its own. Opened in the
 * page itself, a link would be dropped when the next one starts, and a link that no longer works
 * would replace the page with an error. Storage sends the photo as an attachment, so the frame
 * stays empty; if it shows a page from elsewhere instead, that is an error and `onError` is told.
 *
 * The frame stays until the page is closed or reloaded, also while the runner follows links on
 * this site: on a slow connection a photo can wait in the queue for longer than its link lives,
 * and only its frame can start it, or tell that it failed.
 */
export function savePhoto(url: string, onError: () => void): void {
  // Every browser there is Safari, where a download from a frame is not known to work.
  if (oneAtATime(navigator)) {
    window.location.assign(url);
    return;
  }
  const frame = document.createElement("iframe");
  frame.hidden = true;
  frame.title = "Photo download";
  frame.tabIndex = -1;
  frame.referrerPolicy = "no-referrer";
  frame.addEventListener("load", () => {
    if (frame.contentDocument === null) onError();
  });
  frame.src = url;
  document.body.append(frame);
  frames.push(frame);
}

/** Drops what still waits in the browser's queue; a download already running carries on. */
export function dropWaiting(): void {
  for (const frame of frames.splice(0)) frame.remove();
}
