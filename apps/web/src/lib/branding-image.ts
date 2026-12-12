/**
 * Event logo and cover images are prepared in the browser before upload: the API accepts
 * PNG, JPEG or WebP up to 2 MB and 16 megapixels, and server actions refuse bodies over
 * 6 MB before the action runs. Phone photos are often larger, and many are multi-picture
 * JPEGs, so JPEGs are always redrawn as a plain JPEG and anything too big is scaled down.
 */
export const BRANDING_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export type BrandingType = (typeof BRANDING_TYPES)[number];
/** Below the API's 2 MiB limit, with room for rounding. */
export const BRANDING_TARGET_BYTES = 2_000_000;
export const BRANDING_MAX_PIXELS = 16_000_000;
/** Longest side of a redrawn image; plenty for a cover shown on screens. */
export const BRANDING_MAX_EDGE = 2560;
export const JPEG_QUALITIES = [0.9, 0.85, 0.8, 0.7, 0.6] as const;
/** Each further attempt shrinks the sides to this share of the previous attempt. */
export const SHRINK_STEP = 0.75;
export const MAX_ATTEMPTS = 6;

export function isBrandingType(type: string): type is BrandingType {
  return (BRANDING_TYPES as readonly string[]).includes(type);
}

/** Whether a picture must be redrawn before upload (JPEGs always, to drop extra pictures). */
export function needsRedraw(type: BrandingType, bytes: number, width: number, height: number): boolean {
  return type === "image/jpeg" || bytes > BRANDING_TARGET_BYTES || width * height > BRANDING_MAX_PIXELS;
}

/** Output size for redraw attempt `attempt` (0-based), never larger than the source. */
export function redrawSize(width: number, height: number, attempt: number): { width: number; height: number } {
  let scale = Math.min(1, BRANDING_MAX_EDGE / Math.max(width, height));
  scale = Math.min(scale, Math.sqrt(BRANDING_MAX_PIXELS / (width * height)));
  scale *= SHRINK_STEP ** attempt;
  return { width: Math.max(1, Math.floor(width * scale)), height: Math.max(1, Math.floor(height * scale)) };
}

/** Encoder qualities to try at each size; PNG has none. */
export function qualitiesFor(type: BrandingType): readonly (number | undefined)[] {
  return type === "image/png" ? [undefined] : JPEG_QUALITIES;
}

export function brandingFileName(type: BrandingType): string {
  return `branding.${type === "image/png" ? "png" : type === "image/jpeg" ? "jpg" : "webp"}`;
}

/** Fixed messages shown next to the file field (never browser error text). */
export const BRANDING_MESSAGES = {
  preparing: "Preparing the image…",
  type: "Choose a PNG, JPEG or WebP image.",
  unreadable: "That image could not be read. Save it again as a PNG, JPEG or WebP and try again.",
  tooLarge: "That image could not be made smaller than 2 MB. Choose a smaller image.",
} as const;
