/**
 * Event brand colour for runner pages. The organizer picks any hex colour, so text on it is
 * chosen by WCAG contrast: white or near-black, whichever reads better. Without a colour the
 * fotosho indigo is used (owner's decision, 16 December 2026; it was the old site green #214E3D).
 */
export const DEFAULT_BRAND = "#151447";
export const DARK_TEXT = "#111111";
export const LIGHT_TEXT = "#FFFFFF";
/** WCAG AA for normal-size text. */
export const READABLE_RATIO = 4.5;

const HEX = /^#[0-9A-Fa-f]{6}$/;

export function normalizeHex(value: string | null | undefined): string | null {
  return value && HEX.test(value) ? value.toUpperCase() : null;
}

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** WCAG relative luminance of a #RRGGBB colour. */
export function luminance(hex: string): number {
  const n = Number.parseInt(hex.slice(1), 16);
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

export interface BrandTheme {
  /** The brand colour, or the fotosho indigo. */
  brand: string;
  /** Text colour on the brand colour. */
  onBrand: string;
  /** Contrast of onBrand on brand. */
  ratio: number;
  readable: boolean;
  /** Whether onBrand is white (for wording such as "Button text will be white"). */
  lightText: boolean;
}

export function brandTheme(color: string | null | undefined): BrandTheme {
  const brand = normalizeHex(color) ?? DEFAULT_BRAND;
  const light = contrastRatio(brand, LIGHT_TEXT);
  const dark = contrastRatio(brand, DARK_TEXT);
  const lightText = light >= dark;
  const ratio = lightText ? light : dark;
  return { brand, onBrand: lightText ? LIGHT_TEXT : DARK_TEXT, ratio, readable: ratio >= READABLE_RATIO, lightText };
}

/** CSS custom properties that the branding previews read (--brand, --on-brand). */
export function brandStyle(color: string | null | undefined): Record<string, string> {
  const theme = brandTheme(color);
  return { "--brand": theme.brand, "--on-brand": theme.onBrand };
}

/** Up to two letters for a logo tile when there is no logo: "Karachi Marathon 2027" -> "KM". */
export function eventInitials(name: string): string {
  const words = name.match(/[\p{L}\p{N}]+/gu) ?? [];
  const letters = words.filter((w) => /^\p{L}/u.test(w)).map((w) => w[0] ?? "");
  const picked = letters.length >= 2 ? letters.slice(0, 2) : [...(words[0] ?? "").slice(0, 2)];
  return picked.join("").toUpperCase() || "?";
}
