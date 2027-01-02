"use client";

import { useEffect, useRef, useState } from "react";
import {
  carryOnLabel,
  describeListFailure,
  describeRun,
  oneAtATime,
  runDownloads,
  unfinished,
  withLateFailures,
  type LinkResult,
  type ListResult,
  type RunResult,
} from "../lib/download-all.ts";
import { useScriptReady } from "../lib/script-ready.ts";

export interface DownloadAllProps {
  label: string;
  /** The gallery's event, compared with the signed-in one; null on the orders page. */
  eventId: string | null;
  /** Everything the runner may download now, read again at each press. */
  list: (eventId: string | null) => Promise<ListResult>;
  /** A fresh short-lived link to one photo. */
  link: (photoId: string) => Promise<LinkResult>;
}

/**
 * One hidden frame per photo. A link opened in the page itself would be dropped when the next
 * one starts, and an expired link would replace the page with an error. In a frame each download
 * stands alone. S3 sends the photo as an attachment, so the frame stays empty; if it shows a
 * page from elsewhere instead, that page is an error and the photo did not download. The frame
 * stays until the page is left: on a slow connection a photo can wait in the browser's queue
 * for longer than its link lives, and only its frame can tell that it failed.
 */
function saveInFrame(url: string, onError: () => void): HTMLIFrameElement {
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
  return frame;
}

type Phase = { at: "idle" } | { at: "listing" } | { at: "running"; position: number; total: number } | { at: "refused"; text: string } | { at: "done"; result: RunResult };

export function DownloadAll({ label, eventId, list, link }: DownloadAllProps) {
  const ready = useScriptReady();
  const [phase, setPhase] = useState<Phase>({ at: "idle" });
  const [late, setLate] = useState<string[]>([]);
  // A second press arrives before React draws the disabled button, so a ref decides.
  const busy = useRef(false);
  const stop = useRef(false);
  const wake = useRef<(() => void) | null>(null);
  const frames = useRef<HTMLIFrameElement[]>([]);
  const main = useRef<HTMLButtonElement>(null);

  /** Drops what still waits in the browser's queue; a download already running carries on. */
  function clearFrames() {
    for (const frame of frames.current.splice(0)) frame.remove();
  }

  // Leaving the page ends the run.
  useEffect(() => {
    stop.current = false;
    return () => {
      stop.current = true;
      clearFrames();
    };
  }, []);

  async function run(only: string[] | null) {
    if (busy.current) return;
    busy.current = true;
    stop.current = false;
    setLate([]);
    try {
      let photoIds = only;
      if (!photoIds) {
        setPhase({ at: "listing" });
        const found = await list(eventId).catch((): ListResult => ({ ok: false, why: "failed" }));
        if (!found.ok) {
          setPhase({ at: "refused", text: describeListFailure(found.why) });
          return;
        }
        photoIds = found.photoIds;
        // All of them again, so nothing from an earlier run needs to wait any longer.
        clearFrames();
      }
      const total = photoIds.length;
      const result = await runDownloads({
        photoIds,
        link,
        save: (photoId, url) => {
          frames.current.push(saveInFrame(url, () => setLate((ids) => [...ids, photoId])));
        },
        wait: (ms) =>
          new Promise((resolve) => {
            wake.current = resolve;
            window.setTimeout(resolve, ms);
          }),
        stopped: () => stop.current,
        progress: (position) => setPhase({ at: "running", position, total }),
      });
      setPhase({ at: "done", result });
    } finally {
      busy.current = false;
    }
  }

  const working = phase.at === "listing" || phase.at === "running";
  const result = phase.at === "done" ? withLateFailures(phase.result, late) : null;
  const outcome = result ? describeRun(result) : phase.at === "refused" ? { text: phase.text, error: true } : null;
  const carryOn = result ? carryOnLabel(result) : null;
  // Read out the start and every fifth photo; the line on screen shows each one.
  const spoken =
    phase.at === "running" ? `Downloading photo ${phase.position - ((phase.position - 1) % 5)} of ${phase.total}.` : phase.at === "listing" ? "Getting your photos." : "";

  if (ready && oneAtATime(navigator)) {
    return <p className="hm-dlall hm-dlall__note">On an iPhone or iPad, save your photos one at a time with each photo&rsquo;s Download button.</p>;
  }
  return (
    <div className="hm-dlall">
      <div className="hm-dlall__row">
        <button
          ref={main}
          type="button"
          className="hm-btn hm-btn--secondary"
          disabled={!ready}
          // Not "disabled" while it works: that would drop the keyboard's place on the page.
          aria-disabled={working || undefined}
          onClick={() => void run(result && carryOn ? unfinished(result) : null)}
        >
          {working ? "Downloading…" : (carryOn ?? label)}
        </button>
        {phase.at === "running" ? (
          <button
            type="button"
            className="hm-btn hm-btn--secondary"
            onClick={() => {
              stop.current = true;
              wake.current?.();
              main.current?.focus();
            }}
          >
            Stop
          </button>
        ) : null}
        {working ? (
          <p className="hm-dlall__count" aria-hidden="true">
            {phase.at === "running" ? `Photo ${phase.position} of ${phase.total}` : "Getting your photos…"}
          </p>
        ) : null}
      </div>
      {working ? <p className="hm-dlall__note"><strong>If your browser asks to download multiple files, choose Allow.</strong> Keep this page open until it finishes.</p> : null}
      <div role="status">
        {outcome ? <p className={outcome.error ? "hm-dlall__said hm-dlall__said--error" : "hm-dlall__said"}>{outcome.text}</p> : null}
        {spoken ? <span className="visually-hidden">{spoken}</span> : null}
      </div>
    </div>
  );
}
