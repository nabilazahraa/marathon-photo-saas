/**
 * Framing for event branding pictures: the organizer drags and zooms a picture inside a frame
 * and the browser saves exactly what the frame shows. The cover frame is 12:5 and the picture
 * always fills it; the logo frame is square and, zoomed out, the whole logo fits with clear
 * space around it. Pure geometry so it can be tested without a browser.
 */
export interface FrameSpec {
  /** Width divided by height. */
  ratio: number;
  /** Saved width in pixels at most (the height follows the ratio). */
  maxWidth: number;
  /** "cover": at zoom 1 the picture fills the frame. "contain": at zoom 1 it fits inside. */
  fit: "cover" | "contain";
}

export const COVER_FRAME: FrameSpec = { ratio: 2400 / 1000, maxWidth: 2400, fit: "cover" };
export const LOGO_FRAME: FrameSpec = { ratio: 1, maxWidth: 800, fit: "contain" };
export const MAX_ZOOM = 3;
/** Share of the spare width or height one arrow-key press moves the picture. */
export const KEY_STEP = 0.05;

/**
 * x and y run from 0 to 1: 0 puts the picture's left (top) edge on the frame's left (top)
 * edge, 1 puts its right (bottom) edge on the frame's right (bottom) edge, 0.5 centres it.
 */
export interface FramePosition {
  zoom: number;
  x: number;
  y: number;
}

export const CENTRED: FramePosition = { zoom: 1, x: 0.5, y: 0.5 };

type Size = { width: number; height: number };

function clamp(value: number, low: number, high: number, fallback: number): number {
  return Number.isFinite(value) ? Math.min(high, Math.max(low, value)) : fallback;
}

export function clampPosition(position: FramePosition): FramePosition {
  return {
    zoom: clamp(position.zoom, 1, MAX_ZOOM, 1),
    x: clamp(position.x, 0, 1, 0.5),
    y: clamp(position.y, 0, 1, 0.5),
  };
}

/** The picture's size in frame widths and heights at a zoom. */
export function frameScale(image: Size, zoom: number, spec: FrameSpec): Size {
  const ratio = image.width / image.height;
  const widthLimited = spec.fit === "cover" ? ratio > spec.ratio : ratio <= spec.ratio;
  const base = widthLimited ? { width: ratio / spec.ratio, height: 1 } : { width: 1, height: spec.ratio / ratio };
  return { width: base.width * zoom, height: base.height * zoom };
}

/** Whether the picture can move along each axis (it is not exactly as wide or tall as the frame). */
export function movable(image: Size, zoom: number, spec: FrameSpec): { x: boolean; y: boolean } {
  const scale = frameScale(image, zoom, spec);
  return { x: Math.abs(scale.width - 1) > 1e-9, y: Math.abs(scale.height - 1) > 1e-9 };
}

/** Moves the picture by a drag of dx, dy screen pixels in a frame of the given size. */
export function dragPosition(position: FramePosition, image: Size, frame: Size, spec: FrameSpec, dx: number, dy: number): FramePosition {
  const scale = frameScale(image, position.zoom, spec);
  const can = movable(image, position.zoom, spec);
  return clampPosition({
    zoom: position.zoom,
    x: can.x ? position.x - dx / ((scale.width - 1) * frame.width) : position.x,
    y: can.y ? position.y - dy / ((scale.height - 1) * frame.height) : position.y,
  });
}

/** Where the picture sits in the frame, in percent of the frame (for CSS and for drawing). */
export function frameBox(image: Size, position: FramePosition, spec: FrameSpec): { width: number; height: number; left: number; top: number } {
  const scale = frameScale(image, position.zoom, spec);
  return {
    width: scale.width * 100,
    height: scale.height * 100,
    left: -(scale.width - 1) * position.x * 100,
    top: -(scale.height - 1) * position.y * 100,
  };
}

/**
 * Saved size: the frame's maximum width, or fewer pixels when the picture has fewer across the
 * frame (never enlarged), and three quarters smaller on each further attempt to fit the limit.
 */
export function outputSize(image: Size, position: FramePosition, spec: FrameSpec, attempt = 0): Size {
  const across = image.width / frameScale(image, position.zoom, spec).width;
  const width = Math.max(Math.ceil(spec.ratio * 5), Math.floor(Math.min(spec.maxWidth, across) * 0.75 ** attempt));
  return { width, height: Math.max(5, Math.round(width / spec.ratio)) };
}

/** Where to draw the whole picture on a canvas of the saved size (the canvas clips the rest). */
export function drawRect(image: Size, position: FramePosition, spec: FrameSpec, canvas: Size): { x: number; y: number; width: number; height: number } {
  const box = frameBox(image, position, spec);
  return {
    x: (box.left / 100) * canvas.width,
    y: (box.top / 100) * canvas.height,
    width: (box.width / 100) * canvas.width,
    height: (box.height / 100) * canvas.height,
  };
}
