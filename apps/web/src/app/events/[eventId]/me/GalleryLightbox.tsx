"use client";

import { useEffect, useRef, useState, type MouseEvent } from "react";
import { LIGHTBOX_FAILED, lightboxKey } from "../../../../lib/gallery-lightbox.ts";

export interface LightboxPhoto {
  photoId: string;
  previewUrl: string;
}

export interface GalleryLightboxProps {
  photos: LightboxPhoto[];
  /** A valid index into photos; the parent closes the pop-up when there is none. */
  index: number;
  onIndex: (index: number) => void;
  onClose: () => void;
  classes: Record<string, string>;
}

/**
 * The runner's watermarked preview in a pop-up over the gallery, so it opens on the same
 * screen. Left and right arrows (or the buttons) step through this page's photos; Escape,
 * the close button or a click on the backdrop closes it.
 */
export function GalleryLightbox({ photos, index, onIndex, onClose, classes }: GalleryLightboxProps) {
  const dialog = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const photo = photos[index];
  const count = photos.length;
  const hasPrev = index > 0;
  const hasNext = index < count - 1;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const action = lightboxKey(event, index, count);
      if (action === "close") onClose();
      else if (action === "prev") onIndex(index - 1);
      else if (action === "next") onIndex(index + 1);
      else if (event.key === "Tab") {
        // Keep Tab cycling among the pop-up's own buttons.
        const buttons = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
        if (buttons.length === 0) return;
        event.preventDefault();
        const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
        const next = at === -1 ? 0 : (at + (event.shiftKey ? -1 : 1) + buttons.length) % buttons.length;
        buttons[next]!.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, count, onClose, onIndex]);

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

  // The step buttons stay mounted at the ends (aria-disabled, not removed or disabled), so
  // focus is never dropped when the runner reaches the first or last photo.
  const step = (to: number, allowed: boolean) => (event: MouseEvent) => {
    event.stopPropagation();
    if (allowed) onIndex(to);
  };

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
      {count > 1 ? (
        <>
          <button
            type="button"
            className={`${classes.lightboxNav} ${classes.lightboxPrev}`}
            aria-label="Previous photo"
            aria-disabled={!hasPrev}
            onClick={step(index - 1, hasPrev)}
          >
            ‹
          </button>
          <button
            type="button"
            className={`${classes.lightboxNav} ${classes.lightboxNext}`}
            aria-label="Next photo"
            aria-disabled={!hasNext}
            onClick={step(index + 1, hasNext)}
          >
            ›
          </button>
        </>
      ) : null}
      {/* Keyed by photo: each photo starts with its own loading state. */}
      <LightboxImage key={photo.photoId} photo={photo} position={`${index + 1} of ${count}`} classes={classes} />
      <p className={classes.lightboxCount} aria-hidden="true">
        {index + 1} / {count}
      </p>
    </div>
  );
}

function LightboxImage({ photo, position, classes }: { photo: LightboxPhoto; position: string; classes: Record<string, string> }) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  return (
    <>
      <p className={classes.lightboxStatus} role="status" aria-live="polite">
        {state === "loading" ? "Loading…" : null}
        {state === "failed" ? LIGHTBOX_FAILED : null}
      </p>
      {/* Short-lived signed links: no image optimizer. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        className={classes.lightboxImage}
        src={photo.previewUrl}
        alt={`Watermarked preview of race photo ${position}`}
        referrerPolicy="no-referrer"
        onLoad={() => setState("ready")}
        onError={() => setState("failed")}
        onClick={(event) => event.stopPropagation()}
        style={{ visibility: state === "ready" ? "visible" : "hidden" }}
      />
    </>
  );
}
