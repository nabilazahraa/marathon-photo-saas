import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { COURSE_PHOTO, faceCorners, faceMarks, HERO_INTERVAL_MS, HERO_SLIDES, onPhone, PHONE_BAND, phoneBox } from "../src/lib/hero-slides.ts";

// P6-043: the homepage hero cycles through photos every three seconds, holds on hover, and the
// logo's bracket box marks faces only (owner request, 22 December 2026). P6-044 removed its pause
// button and put the last photo behind the organizer panel's heading (requests of the same day).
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

  it("holds the photo on hover, on focus, in a hidden tab and for reduced motion", () => {
    const view = read("src/components/HeroSlideshow.tsx");
    assert.match(view, /^"use client";/);
    for (const event of ["pointerenter", "pointerleave", "focusin", "focusout"]) assert.match(view, new RegExp(`hero\\.addEventListener\\("${event}"`), event);
    // A tap is not a hover, and focus a click leaves behind is not a hold.
    assert.match(view, /if \(event\.pointerType === "mouse"\) setHovered\(true\);/);
    assert.match(view, /if \(target instanceof Element\) setFocused\(target\.matches\(":focus-visible"\)\);/);
    assert.match(view, /if \(img\?\.complete\) markLoaded\(i\);/);
    // The next photo fades in only once it has loaded.
    assert.match(view, /if \(paused \|\| slides\.length < 2 \|\| !nextReady\) return;/);
    assert.match(view, /onLoad=\{\(\) => markLoaded\(i\)\}/);
    assert.match(view, /matchMedia\("\(prefers-reduced-motion: reduce\)"\)/);
    assert.match(view, /addEventListener\("visibilitychange"/);
    assert.match(view, /const paused = hovered \|\| focused \|\| hidden \|\| still;/);
    assert.match(view, /const next = \(index \+ 1\) % slides\.length;\s+setIndex\(next\);\s+setReach\(\(r\) => Math\.max\(r, next \+ 1\)\);\s+\}, HERO_INTERVAL_MS\);/);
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

  it("has no pause button (P6-044)", () => {
    const view = read("src/components/HeroSlideshow.tsx");
    assert.doesNotMatch(view, /<button|aria-pressed|stopped/);
    assert.doesNotMatch(read("src/app/home.css"), /hm-hero__pause/);
  });

  it("keeps the nav legible on bright photos", () => {
    const css = read("src/app/home.css");
    assert.match(css, /\.hm-hero__photo::after \{[^}]*linear-gradient\(180deg, color-mix\(in oklab, var\(--color-ink\) 85%, transparent\) 0%, color-mix\(in oklab, var\(--color-ink\) 55%, transparent\) 15%, transparent 30%\)/);
  });
});

describe("organizer panel photo (P6-044)", () => {
  const page = read("src/app/page.tsx");
  const css = read("src/app/home.css");

  it("shows the hero's last photo, decorative, behind the heading and the two buttons", () => {
    const last = HERO_SLIDES.at(-1)!;
    assert.deepEqual([COURSE_PHOTO.src, COURSE_PHOTO.width, COURSE_PHOTO.height], [last.src, last.width, last.height]);
    assert.match(page, /<figure className="hm-course__photo" aria-hidden="true">\s*<span className="hm-course__shot">\s*<img src=\{COURSE_PHOTO\.src\} width=\{COURSE_PHOTO\.width\} height=\{COURSE_PHOTO\.height\} alt="" loading="lazy" decoding="async" \/>/);
    assert.match(page, /<\/figure>\s*<h2 id="staff-title">Bring your race to fotosho<\/h2>\s*<div className="hm-course__acts">\s*<Link className="hm-btn hm-btn--primary" href="\/contact">Talk to us<\/Link>\s*<Link className="hm-btn hm-btn--on-ink" href="\/login">Staff sign in<\/Link>/);
    assert.match(page, /<section className="hm-staff" id="organizers" aria-labelledby="staff-title">/);
    // An ink surface: focus rings take the on-ink colour.
    assert.match(page, /<div className="hm-course__panel hm-on-ink">/);
  });

  it("keeps the heading above the faces and the buttons below them, on one row", () => {
    // --course-foot is the panel's bottom padding plus one 48px button row; the photo hangs from it.
    assert.match(css, /\.hm-course__panel \{ --course-foot: calc\(var\(--space-2xl\) \+ var\(--space-sm\) \+ 48px\);[^}]*gap: var\(--space-2xl\); padding: [^;]* calc\(var\(--space-2xl\) \+ var\(--space-sm\)\);/);
    assert.match(css, /\.hm-course__panel \{ --course-foot: calc\(var\(--space-xl\) \+ var\(--space-md\) \+ 48px\); gap: 44vw; padding: var\(--space-xl\) var\(--space-lg\) calc\(var\(--space-xl\) \+ var\(--space-md\)\); \}/);
    assert.match(css, /\.hm-course__acts \{[^}]*display: flex;[^}]*\}/);
    assert.doesNotMatch(css, /\.hm-course__acts \{[^}]*flex-wrap/);
    assert.match(css, /@media \(max-width: 22\.5rem\), \(min-width: 60\.0625rem\) and \(max-width: 64rem\) \{\s*\.hm-course__acts \.hm-btn \{ padding-inline: var\(--space-md\); \}/);
    assert.match(css, /\.hm-course__shot > \.hm-face path \{ stroke-width: clamp\(1\.5px, 0\.55cqw, 3px\); \}/);
  });

  it("keeps the three stages and their copy, as a list", () => {
    assert.match(page, /<ol className="hm-course__stages" role="list">/);
    assert.equal(page.match(/<li className="hm-course__stage">/g)?.length, 3);
    for (const text of ["Before the start", "On the course", "After the finish", "Publish your event and upload the roster", "Invite your team, each limited to their own events", "Upload straight to the events you’re assigned", "Bib matches appear as you upload", "See only your own events, never the roster", "Your participants buy their photos", "Follow sales, payouts and invoices"]) {
      assert.ok(page.includes(text), text);
    }
    assert.match(page, /<li className="hm-course__flag" aria-hidden="true" \/>/);
  });

  it("marks only faces inside the clear band the panel shows at every width", () => {
    // home.css: the photo is 185% of the panel's width, pulled left by 28.4%, and the line 80% down
    // it hangs just above the buttons; its fade is clear between 55% and 78%.
    assert.match(css, /\.hm-course__shot \{ --w: 185cqw; --h: calc\(var\(--w\) \* 1050 \/ 1600\);[^}]*left: -28\.4cqw; top: calc\(100cqh - var\(--course-foot\) - var\(--space-xs\) - var\(--h\) \* 0\.8\);/);
    assert.equal(COURSE_PHOTO.band[1], 80);
    const [shownLeft, shownRight] = [(28.4 / 185) * 100, (128.4 / 185) * 100];
    const ratio = COURSE_PHOTO.width / COURSE_PHOTO.height;
    assert.ok(COURSE_PHOTO.faces.length >= 6);
    for (const [cx, cy, size] of COURSE_PHOTO.faces) {
      const half = (size * ratio) / 2;
      assert.ok(cy - half >= COURSE_PHOTO.band[0] && cy + half <= COURSE_PHOTO.band[1], `face ${cx},${cy} in the band`);
      assert.ok(cx - size / 2 >= shownLeft + 1 && cx + size / 2 <= shownRight - 1, `face ${cx},${cy} inside the panel`);
    }
  });

  it("draws the same square bracket box as the hero, without the phone flag", () => {
    assert.deepEqual(faceCorners({ width: 200, height: 100 }, [50, 50, 20]), [
      { corner: "tl", left: "40%", top: "30%", width: "8.4%" },
      { corner: "br", left: "51.6%", top: "53.2%", width: "8.4%" },
    ]);
    assert.match(page, /faceCorners\(COURSE_PHOTO, face\)\.map\(\(mark\) => \(\s*<svg key=\{`\$\{f\}-\$\{mark\.corner\}`\} className=\{`hm-face hm-face--\$\{mark\.corner\}`\}/);
  });

  it("uses the hero's ink duotone, fading to solid ink at the photo's top and bottom edges", () => {
    assert.match(css, /\.hm-course__shot > img \{[^}]*filter: grayscale\(1\) contrast\(1\.3\) brightness\(1\.2\); \}/);
    assert.match(css, /\.hm-course__shot::before \{[^}]*background: var\(--color-ink\); mix-blend-mode: lighten; \}/);
    assert.match(css, /\.hm-course__shot::after \{[^}]*linear-gradient\(180deg, var\(--color-ink\) 0%,[^;]*var\(--color-ink\) 100%\); \}/);
    assert.match(css, /\.hm-course__panel \{[^}]*overflow: hidden;[^}]*background: var\(--color-ink\);/);
  });
});
