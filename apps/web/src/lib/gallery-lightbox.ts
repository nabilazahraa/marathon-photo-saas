/** Pure rules for the gallery's pop-up preview, kept apart from React so they can be tested. */

export interface ClickLike {
  button: number;
  metaKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
}

export interface KeyLike {
  key: string;
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  defaultPrevented?: boolean;
}

/** A plain left click opens the pop-up; Cmd/Ctrl/Shift/Alt or another button keeps the browser's new tab. */
export function opensInPlace(event: ClickLike): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

export type LightboxAction = "close" | "prev" | "next" | null;

/**
 * What a key press does in the pop-up. Arrows step only within the page and never with a
 * modifier held, so browser shortcuts such as Alt+Left (Back) keep working on their own.
 */
export function lightboxKey(event: KeyLike, index: number, count: number): LightboxAction {
  if (event.defaultPrevented) return null;
  if (event.key === "Escape") return "close";
  if (event.altKey || event.metaKey || event.ctrlKey) return null;
  if (event.key === "ArrowLeft" && index > 0) return "prev";
  if (event.key === "ArrowRight" && index < count - 1) return "next";
  return null;
}

/** The photo the pop-up may show, or null when the index no longer names one (close it). */
export function shownIndex(index: number | null, count: number): number | null {
  return index !== null && Number.isInteger(index) && index >= 0 && index < count ? index : null;
}

export const LIGHTBOX_FAILED = "This preview could not be loaded. Close it and reload the page to try again.";
