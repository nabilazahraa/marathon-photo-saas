import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { faceMarks, HERO_INTERVAL_MS, HERO_SLIDES, onPhone, PHONE_BAND, phoneBox } from "../src/lib/hero-slides.ts";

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

  it("uses free Unsplash photos for every slide after the stride, each one named in the source", () => {
    const source = read("src/lib/hero-slides.ts");
    assert.match(source, /Unsplash License: commercial use allowed, no credit\s+\/\/ required/);
    const ids = [...source.matchAll(/unsplash\.com\/photos\/([A-Za-z0-9_-]+)/g)].map((m) => m[1]);
    assert.deepEqual(ids, ["kt6GAISxHzk", "7MirWRrL-9Y", "H3YvH_LALTc", "WivYzpzTJEQ", "fW-drUfhcwc"]);
    for (const slide of HERO_SLIDES.slice(1)) {
      assert.match(slide.src, /^\/img\/home\/hero\//);
      assert.equal(slide.width, 1600, `${slide.src} is the full 1600 px download, not a preview`);
    }
  });

  it("describes each photo at its real size", () => {
    for (const slide of HERO_SLIDES) {
      assert.deepEqual(jpegSize(readFileSync(join(WEB, "public", slide.src))), [slide.width, slide.height], slide.src);
    }
  });

  it("marks faces only: none on the stride, every box inside its photo", () => {
    const faces = Object.fromEntries(HERO_SLIDES.map((s) => [s.src.split("/").pop(), s.faces.length]));
    assert.deepEqual(faces, { "hero-stride.jpg": 0, "finish-vancouver.jpg": 2, "finish-flag.jpg": 1, "group-jakarta.jpg": 5, "runners-toward.jpg": 4, "runners-above.jpg": 9 });
    for (const slide of HERO_SLIDES) {
      const ratio = slide.width / slide.height;
      for (const [cx, cy, size] of slide.faces) {
        assert.ok(cx - size / 2 >= 0 && cx + size / 2 <= 100, `${slide.src} x`);
        assert.ok(cy - (size * ratio) / 2 >= 0 && cy + (size * ratio) / 2 <= 100, `${slide.src} y`);
      }
    }
  });

  it("keeps every face in view and clear of the left fade on wide screens", () => {
    // home.css: the photo box is 64% of the hero's width and the hero is at most 440px tall, so
    // from a 1024px laptop to a 2560px screen its shape runs from about 1.8 to 3.75 times as wide
    // as tall. The slide covers it, placed by `focus`; the fade on its left is heaviest over the
    // first 14%, and the 64px nav lies over its top (64 / 440 of its height).
    for (const aspect of [1.8, 2.1, 2.43, 2.8, 3.3, 3.75]) {
      for (const slide of HERO_SLIDES) {
        const ratio = slide.width / slide.height;
        const width = Math.max(aspect, ratio);
        const height = width / ratio;
        const left = (aspect - width) * slide.focus[0];
        const top = (1 - height) * slide.focus[1];
        for (const [cx, cy, size] of slide.faces) {
          const side = (size / 100) * width;
          const x = left + (cx / 100) * width - side / 2;
          const y = top + (cy / 100) * height - side / 2;
          const where = `${slide.src} face ${cx},${cy} at ${aspect}`;
          assert.ok(x >= 0.14 * aspect && x + side <= 0.99 * aspect, `${where}: x`);
          assert.ok(y >= 64 / 440 && y + side <= 0.99, `${where}: y`);
        }
      }
    }
  });

  it("on phones shows brackets only for faces wholly inside the square's clear band", () => {
    const css = read("src/app/home.css");
    // The band's numbers come from the phone fade: clear from 10% to 34%, mostly ink by 46%.
    assert.match(css, /transparent 10%, transparent 34%, color-mix\(in oklab, var\(--color-ink\) 92%, transparent\) 46%/);
    assert.deepEqual([PHONE_BAND.top, PHONE_BAND.bottom], [10, 38]);
    assert.match(css, /\.hm-face--wide \{ display: none; \}/);
    for (const slide of HERO_SLIDES) {
      const { width, left, top } = slide.mobile;
      const height = width / (slide.width / slide.height);
      assert.ok(left <= 0 && left + width >= 100, `${slide.src} covers the square's width`);
      assert.ok(top <= 0 && top + height >= 50, `${slide.src} covers the square past the fade`);
      const shown = slide.faces.filter((face) => onPhone(slide, face));
      if (slide.faces.length > 0) assert.ok(shown.length > 0, `${slide.src} shows a face on phones`);
      for (const face of shown) {
        const box = phoneBox(slide, face);
        assert.ok(box.left >= 2 && box.right <= 98 && box.top >= 10 && box.bottom <= 38, `${slide.src} face ${face.join(",")}`);
        assert.ok(!(box.right > 84 && box.top < 16), `${slide.src} face ${face.join(",")} clears the pause button`);
      }
      const marks = faceMarks(slide);
      assert.deepEqual(marks.map((m) => m.phone), slide.faces.flatMap((face) => [onPhone(slide, face), onPhone(slide, face)]));
    }
  });

  it("draws the logo's box as a paper top-left and a lime bottom-right corner of a square", () => {
    const slide = { src: "/x.jpg", width: 200, height: 100, focus: [0.5, 0.5] as const, mobile: { width: 200, left: -50, top: 0 }, faces: [[50, 50, 20]] as const };
    assert.deepEqual(faceMarks(slide), [
      { corner: "tl", left: "40%", top: "30%", width: "8.4%", phone: false },
      { corner: "br", left: "51.6%", top: "53.2%", width: "8.4%", phone: false },
    ]);
    assert.deepEqual(faceMarks({ ...slide, faces: [] }), []);
    const css = read("src/app/home.css");
    assert.match(css, /\.hm-face--tl path \{ stroke: var\(--color-on-ink\); \}/);
    assert.match(css, /\.hm-face--br path \{ stroke: var\(--color-accent\); \}/);
  });

  it("holds the photo on hover, on focus, when paused, in a hidden tab and for reduced motion", () => {
    const view = read("src/components/HeroSlideshow.tsx");
    assert.match(view, /^"use client";/);
    for (const event of ["pointerenter", "pointerleave", "focusin", "focusout"]) assert.match(view, new RegExp(`hero\\.addEventListener\\("${event}"`), event);
    // A tap is not a hover, and focus left on the pause button by a click is not a hold.
    assert.match(view, /if \(event\.pointerType === "mouse"\) setHovered\(true\);/);
    assert.match(view, /setFocused\(target\.matches\(":focus-visible"\) && !target\.closest\("\.hm-hero__pause"\)\);/);
    assert.match(view, /if \(img\?\.complete\) markLoaded\(i\);/);
    // The next photo fades in only once it has loaded.
    assert.match(view, /if \(paused \|\| slides\.length < 2 \|\| !nextReady\) return;/);
    assert.match(view, /onLoad=\{\(\) => markLoaded\(i\)\}/);
    assert.match(view, /matchMedia\("\(prefers-reduced-motion: reduce\)"\)/);
    assert.match(view, /addEventListener\("visibilitychange"/);
    assert.match(view, /const paused = hovered \|\| focused \|\| stopped \|\| hidden \|\| still;/);
    assert.match(view, /const next = \(index \+ 1\) % slides\.length;\s+setIndex\(next\);\s+setReach\(\(r\) => Math\.max\(r, next \+ 1\)\);\s+\}, HERO_INTERVAL_MS\);/);
    assert.match(view, /aria-pressed=\{stopped\} aria-label="Pause the photo slideshow"/);
    assert.match(read("src/app/home.css"), /@media \(prefers-reduced-motion: reduce\) \{ \.hm-slide \{ transition: none; \} \}/);
  });

  it("keeps the photos decorative and the brackets hidden from screen readers", () => {
    const view = read("src/components/HeroSlideshow.tsx");
    assert.match(view, /\{i <= reach \? \(\s*<img\s+src=\{slide\.src\}\s+width=\{slide\.width\}\s+height=\{slide\.height\}\s+alt=""/);
    assert.match(view, /className=\{i === index \? "hm-slide hm-slide--faces is-active" : "hm-slide hm-slide--faces"\} style=\{slideStyle\(slide\)\} aria-hidden="true"/);
    assert.match(view, /fetchPriority=\{i === 0 \? "high" : "low"\}/);
  });

  it("crossfades over ink, so no pale paper shows between photos", () => {
    assert.match(read("src/app/home.css"), /\.hm-hero__photo \{[^}]*background: var\(--color-ink\); \}/);
  });

  it("keeps the nav and the pause button legible on bright photos", () => {
    const css = read("src/app/home.css");
    assert.match(css, /\.hm-hero__photo::after \{[^}]*linear-gradient\(180deg, color-mix\(in oklab, var\(--color-ink\) 85%, transparent\) 0%, color-mix\(in oklab, var\(--color-ink\) 55%, transparent\) 15%, transparent 30%\)/);
    assert.match(css, /\.hm-hero__pause \{[^}]*background: color-mix\(in oklab, var\(--color-ink\) 60%, transparent\);/);
  });
});
