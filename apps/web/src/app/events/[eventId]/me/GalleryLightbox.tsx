"use client";

import { useEffect, useRef, useState } from "react";

export interface LightboxPhoto {
  photoId: string;
  previewUrl: string;
}

/**
 * The runner's watermarked preview in a pop-up over the gallery, so it opens on the same
 * screen. Left and right arrows (or the buttons) step through this page's photos; Escape,
 * the close button or a click on the backdrop closes it.
 */
export function GalleryLightbox({
  photos,
  index,
  onIndex,
  onClose,
  classes,
}: {
  photos: LightboxPhoto[];
  index: number;
  onIndex: (index: number) => void;
  onClose: () => void;
  classes: Record<string, string>;
}) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const dialog = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const photo = photos[index];
  const count = photos.length;
  const hasPrev = index > 0;
  const hasNext = index < count - 1;

  // Each photo starts loading afresh.
  useEffect(() => setState("loading"), [index]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      else if (event.key === "ArrowLeft" && hasPrev) onIndex(index - 1);
      else if (event.key === "ArrowRight" && hasNext) onIndex(index + 1);
      else if (event.key === "Tab") {
        // Keep Tab cycling among the pop-up's own buttons.
        const buttons = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>("button:not([disabled])") ?? []);
        if (buttons.length === 0) return;
        event.preventDefault();
        const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
        const next = at === -1 ? 0 : (at + (event.shiftKey ? -1 : 1) + buttons.length) % buttons.length;
        buttons[next]!.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, hasPrev, hasNext, onClose, onIndex]);

  // Lock the page behind the pop-up while it is open, and focus its close button.
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    close.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
      opener?.focus();
    };
  }, []);

  if (!photo) return null;

  return (
    <div
      ref={dialog}
      className={classes.lightbox}
      role="dialog"
      aria-modal="true"
      aria-label={`Photo ${index + 1} of ${count}`}
      onClick={onClose}
    >
      <button ref={close} type="button" className={classes.lightboxClose} aria-label="Close" onClick={onClose}>
        ×
      </button>
      {hasPrev ? (
        <button
          type="button"
          className={`${classes.lightboxNav} ${classes.lightboxPrev}`}
          aria-label="Previous photo"
          onClick={(event) => {
            event.stopPropagation();
            onIndex(index - 1);
          }}
        >
          ‹
        </button>
      ) : null}
      {hasNext ? (
        <button
          type="button"
          className={`${classes.lightboxNav} ${classes.lightboxNext}`}
          aria-label="Next photo"
          onClick={(event) => {
            event.stopPropagation();
            onIndex(index + 1);
          }}
        >
          ›
        </button>
      ) : null}
      <p className={classes.lightboxStatus} role="status" aria-live="polite">
        {state === "loading" ? "Loading…" : null}
        {state === "failed" ? "This preview link has expired. Close and reload the page to see it." : null}
      </p>
      {/* Short-lived signed links: no image optimizer. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        key={photo.photoId}
        className={classes.lightboxImage}
        src={photo.previewUrl}
        alt={`Watermarked preview of race photo ${index + 1} of ${count}`}
        referrerPolicy="no-referrer"
        onLoad={() => setState("ready")}
        onError={() => setState("failed")}
        onClick={(event) => event.stopPropagation()}
        style={{ visibility: state === "ready" ? "visible" : "hidden" }}
      />
      <p className={classes.lightboxCount} aria-hidden="true">
        {index + 1} / {count}
      </p>
    </div>
  );
}
