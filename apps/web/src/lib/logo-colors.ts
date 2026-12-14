/**
 * Suggested brand colours from a logo's pixels (RGBA, as canvas getImageData returns them).
 * Transparent, near-white, near-black and grey pixels are skipped; the rest are grouped
 * into coarse buckets and the most common distinct buckets (each at least a tenth of the
 * most common) are returned as #RRGGBB.
 */
export function suggestColors(pixels: ArrayLike<number>, count: number): string[] {
  const buckets = new Map<number, { n: number; r: number; g: number; b: number }>();
  for (let i = 0; i + 3 < pixels.length; i += 4) {
    const r = pixels[i] ?? 0;
    const g = pixels[i + 1] ?? 0;
    const b = pixels[i + 2] ?? 0;
    const a = pixels[i + 3] ?? 0;
    if (a < 200) continue;
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    if (max > 240 && min > 225) continue; // white
    if (max < 25) continue; // black
    if (max - min < 28) continue; // grey
    if ((max + min) / 2 > 215) continue; // pale tints, mostly anti-aliased edges on white
    const key = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5);
    const bucket = buckets.get(key) ?? { n: 0, r: 0, g: 0, b: 0 };
    bucket.n += 1;
    bucket.r += r;
    bucket.g += g;
    bucket.b += b;
    buckets.set(key, bucket);
  }
  const picked: [number, number, number][] = [];
  const sorted = [...buckets.values()].sort((x, y) => y.n - x.n);
  // A colour must cover a fair share of the logo, not a few blended edge pixels.
  const floor = (sorted[0]?.n ?? 0) * 0.1;
  for (const bucket of sorted) {
    if (bucket.n < floor) break;
    const rgb: [number, number, number] = [bucket.r / bucket.n, bucket.g / bucket.n, bucket.b / bucket.n].map(Math.round) as [number, number, number];
    if (picked.every((other) => distance(other, rgb) > 60)) picked.push(rgb);
    if (picked.length >= count) break;
  }
  return picked.map(([r, g, b]) => `#${[r, g, b].map((c) => c.toString(16).padStart(2, "0")).join("")}`.toUpperCase());
}

function distance(a: [number, number, number], b: [number, number, number]): number {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}
