"use client";

import { useState } from "react";
import { describeRefusal, type LinkResult } from "../lib/download-all.ts";
import { savePhoto } from "../lib/save-photo.ts";
import { useScriptReady } from "../lib/script-ready.ts";

export interface PhotoDownloadProps {
  photoId: string;
  /** Which photo, for a screen reader: "Download photo 2 of 5". */
  label: string;
  /** A fresh short-lived link to the photo, asked for at each press and never kept. */
  link: (photoId: string) => Promise<LinkResult>;
  /** Class names of the button and of the box around it, from the page's stylesheet. */
  className?: string;
  boxClassName?: string;
}

/**
 * P5-003: one photo's Download button. Not a form whose server action redirects to the link,
 * which P6-068 replaced: after one such download Next takes the link for the page's own address
 * and sends every later action there, so nothing on the page worked until it was reloaded. Before
 * the page's script was ready such a form did nothing at all, because the site's form-action rule
 * stops a form that ends at another address; so the button waits for the script.
 */
export function PhotoDownload({ photoId, label, link, className, boxClassName }: PhotoDownloadProps) {
  const ready = useScriptReady();
  const [asking, setAsking] = useState(false);
  const [said, setSaid] = useState<string | null>(null);

  async function download() {
    // A second press while the first is on its way would save the photo twice.
    if (asking) return;
    setAsking(true);
    setSaid(null);
    const got = await link(photoId).catch((): LinkResult => ({ ok: false, why: "failed" }));
    if (got.ok) savePhoto(got.url, () => setSaid(describeRefusal("failed")));
    else setSaid(describeRefusal(got.why));
    setAsking(false);
  }

  return (
    <>
      <div className={boxClassName}>
        <button type="button" className={className} disabled={!ready} aria-disabled={asking || undefined} aria-label={label} onClick={() => void download()}>
          Download
        </button>
      </div>
      {said ? <p className="hm-dlone" role="alert">{said}</p> : null}
    </>
  );
}
