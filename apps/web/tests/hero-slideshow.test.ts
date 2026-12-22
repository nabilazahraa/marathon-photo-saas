import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { faceMarks, HERO_INTERVAL_MS, HERO_SLIDES } from "../src/lib/hero-slides.ts";

// P6-043: the homepage hero cycles through photos every three seconds, holds on hover, and the
// logo's bracket box marks faces only (owner request, 22 December 2026).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");

/** A JPEG's pixel size from its baseline or progressive frame header. */
function jpegSize(bytes: Buffer): [number, number] {
  for (let i = 2; i < bytes.length - 9; ) {
    assert.equal(bytes[i], 0xff, "JPEG marker");
    const marker = bytes[i + 1]!;
    if (marker === 0xc0 || marker === 0xc2) return [bytes.readUInt16BE(i + 7), bytes.readUInt16BE(i + 5)];
    i += 2 + bytes.readUInt16BE(i + 2);
  }
  throw new Error("no frame header");
}

describe("homepage hero slides (P6-043)", () => {
  it("changes photo every three seconds, starting with the stride", () => {
    assert.equal(HERO_INTERVAL_MS, 3000);
    assert.equal(HERO_SLIDES[0]!.src, "/img/home/hero-stride.jpg");
    assert.equal(HERO_SLIDES.length, 6);
    assert.equal(new Set(HERO_SLIDES.map((s) => s.src)).size, HERO_SLIDES.length);
  });

  it("describes each photo at its real size", () => {
    for (const slide of HERO_SLIDES) {
      assert.deepEqual(jpegSize(readFileSync(join(WEB, "public", slide.src))), [slide.width, slide.height], slide.src);
    }
  });

  it("marks faces only: none on the stride or the crowd, every box inside its photo", () => {
    const faces = Object.fromEntries(HERO_SLIDES.map((s) => [s.src.split("/").pop(), s.faces.length]));
    assert.deepEqual(faces, { "hero-stride.jpg": 0, "celebrate.jpg": 4, "finish.jpg": 1, "forest.jpg": 4, "park.jpg": 6, "crowd.jpg": 0 });
    for (const slide of HERO_SLIDES) {
      const ratio = slide.width / slide.height;
      for (const [cx, cy, size] of slide.faces) {
        assert.ok(cx - size / 2 >= 0 && cx + size / 2 <= 100, `${slide.src} x`);
        assert.ok(cy - (size * ratio) / 2 >= 0 && cy + (size * ratio) / 2 <= 100, `${slide.src} y`);
      }
    }
  });

  it("puts every face in the clear band at the top of the square photo on phones", () => {
    // home.css: the square fades into ink below 34% of its height; the nav sits above 10%.
    for (const slide of HERO_SLIDES) {
      const { width, left, top } = slide.mobile;
      const height = width / (slide.width / slide.height);
      assert.ok(left <= 0 && left + width >= 100, `${slide.src} covers the square's width`);
      for (const [cx, cy] of slide.faces) {
        const x = left + (cx / 100) * width;
        const y = top + (cy / 100) * height;
        assert.ok(x > 0 && x < 100 && y > 8 && y < 40, `${slide.src} face at ${x.toFixed(1)}, ${y.toFixed(1)}`);
      }
    }
  });

  it("draws the logo's box as a paper top-left and a lime bottom-right corner of a square", () => {
    const slide = { src: "/x.jpg", width: 200, height: 100, focus: [0.5, 0.5] as const, mobile: { width: 200, left: -50, top: 0 }, faces: [[50, 50, 20]] as const };
    assert.deepEqual(faceMarks(slide), [
      { corner: "tl", left: "40%", top: "30%", width: "8.4%" },
      { corner: "br", left: "51.6%", top: "53.2%", width: "8.4%" },
    ]);
    assert.deepEqual(faceMarks({ ...slide, faces: [] }), []);
    const css = read("src/app/home.css");
    assert.match(css, /\.hm-face--tl path \{ stroke: var\(--color-on-ink\); \}/);
    assert.match(css, /\.hm-face--br path \{ stroke: var\(--color-accent\); \}/);
  });

  it("holds the photo on hover, on focus, when paused, in a hidden tab and for reduced motion", () => {
    const view = read("src/components/HeroSlideshow.tsx");
    assert.match(view, /^"use client";/);
    for (const event of ["mouseenter", "mouseleave", "focusin", "focusout"]) assert.match(view, new RegExp(`hero\\.addEventListener\\("${event}"`), event);
    assert.match(view, /matchMedia\("\(prefers-reduced-motion: reduce\)"\)/);
    assert.match(view, /addEventListener\("visibilitychange"/);
    assert.match(view, /const paused = hovered \|\| focused \|\| stopped \|\| hidden \|\| still;/);
    assert.match(view, /window\.setTimeout\(\(\) => setIndex\(\(i\) => \(i \+ 1\) % slides\.length\), HERO_INTERVAL_MS\)/);
    assert.match(view, /aria-pressed=\{stopped\} aria-label="Pause the photo slideshow"/);
    assert.match(read("src/app/home.css"), /@media \(prefers-reduced-motion: reduce\) \{ \.hm-slide \{ transition: none; \} \}/);
  });

  it("keeps the photos decorative and the brackets hidden from screen readers", () => {
    const view = read("src/components/HeroSlideshow.tsx");
    assert.match(view, /<img src=\{slide\.src\} width=\{slide\.width\} height=\{slide\.height\} alt="" /);
    assert.match(view, /className=\{i === index \? "hm-slide hm-slide--faces is-active" : "hm-slide hm-slide--faces"\} style=\{slideStyle\(slide\)\} aria-hidden="true"/);
    assert.match(view, /fetchPriority=\{i === 0 \? "high" : "low"\}/);
  });
});
