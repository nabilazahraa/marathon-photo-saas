/**
 * Cover framing: the organizer drags and zooms a picture inside a 12:5 frame, and the browser
 * saves exactly the framed part (2400 × 1000, or smaller when the framed part has fewer pixels).
 * Pure geometry so it can be tested without a browser.
 */
export const COVER_WIDTH = 2400;
export const COVER_HEIGHT = 1000;
export const COVER_RATIO = COVER_WIDTH / COVER_HEIGHT;
export const MAX_ZOOM = 3;
/** Share of the spare width or height one arrow-key press moves the picture. */
export const KEY_STEP = 0.05;

/** x and y run from 0 (left or top edge of the picture in the frame) to 1 (right or bottom edge). */
export interface CoverPosition {
  zoom: number;
  x: number;
  y: number;
}

export const CENTRED: CoverPosition = { zoom: 1, x: 0.5, y: 0.5 };

function clamp(value: number, low: number, high: number, fallback: number): number {
  return Number.isFinite(value) ? Math.min(high, Math.max(low, value)) : fallback;
}

export function clampPosition(position: CoverPosition): CoverPosition {
  return {
    zoom: clamp(position.zoom, 1, MAX_ZOOM, 1),
    x: clamp(position.x, 0, 1, 0.5),
    y: clamp(position.y, 0, 1, 0.5),
  };
}

/** The picture's size in frame widths and heights: at zoom 1 it just covers the frame. */
export function coverScale(imageWidth: number, imageHeight: number, zoom: number): { width: number; height: number } {
  const ratio = imageWidth / imageHeight;
  const base = ratio > COVER_RATIO ? { width: ratio / COVER_RATIO, height: 1 } : { width: 1, height: COVER_RATIO / ratio };
  return { width: base.width * zoom, height: base.height * zoom };
}

/** Moves the picture by a drag of dx, dy screen pixels in a frame of the given size. */
export function dragPosition(
  position: CoverPosition,
  image: { width: number; height: number },
  frame: { width: number; height: number },
  dx: number,
  dy: number,
): CoverPosition {
  const scale = coverScale(image.width, image.height, position.zoom);
  const spareX = (scale.width - 1) * frame.width;
  const spareY = (scale.height - 1) * frame.height;
  return clampPosition({
    zoom: position.zoom,
    x: spareX > 0 ? position.x - dx / spareX : position.x,
    y: spareY > 0 ? position.y - dy / spareY : position.y,
  });
}

/** Where the picture sits in the frame, in percent of the frame (for CSS). */
export function coverBox(
  image: { width: number; height: number },
  position: CoverPosition,
): { width: number; height: number; left: number; top: number } {
  const scale = coverScale(image.width, image.height, position.zoom);
  return {
    width: scale.width * 100,
    height: scale.height * 100,
    left: -(scale.width - 1) * position.x * 100,
    top: -(scale.height - 1) * position.y * 100,
  };
}

/** The framed part of the picture, in the picture's own pixels. */
export function coverSource(
  image: { width: number; height: number },
  position: CoverPosition,
): { x: number; y: number; width: number; height: number } {
  const scale = coverScale(image.width, image.height, position.zoom);
  const width = image.width / scale.width;
  const height = image.height / scale.height;
  return { x: (image.width - width) * position.x, y: (image.height - height) * position.y, width, height };
}

/**
 * Saved size for a framed part `sourceWidth` pixels wide: 2400 × 1000 at most, never enlarged,
 * and three quarters smaller on each further attempt to fit the size limit.
 */
export function coverOutputSize(sourceWidth: number, attempt = 0): { width: number; height: number } {
  const width = Math.max(COVER_RATIO * 5, Math.floor(Math.min(COVER_WIDTH, sourceWidth) * 0.75 ** attempt));
  return { width, height: Math.max(5, Math.round(width / COVER_RATIO)) };
}
