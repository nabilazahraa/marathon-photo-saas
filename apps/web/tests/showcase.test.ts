import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { faceCorners } from "../src/lib/hero-slides.ts";
import { findCorners, findLine, SHOWCASE_FINDS, SHOWCASE_PHOTO, zoomStyle } from "../src/lib/showcase.ts";

// P6-045: the homepage's "Every frame you are in" section is one colour race photo with the hero's
// detection box on a face and on a bib, each tied by a line to a zoomed crop and its words (canvas
// "Every frame you are in: section ideas", artboard C2, locked on request, 22 December 2026).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const page = read("src/app/page.tsx");
const css = read("src/app/home.css");
const lib = read("src/lib/showcase.ts");
const section = page.slice(page.indexOf('<section className="hm-showcase"'), page.indexOf('<section className="hm-staff"'));
const num = (value: string) => Number.parseFloat(value);

/** The declarations of the first rule whose selector list is exactly `selector`. */
function rule(selector: string): string {
  const at = css.indexOf(`\n${selector} {`);
  assert.ok(at >= 0, selector);
  return css.slice(at, css.indexOf("}", at));
}

/** A JPEG's pixel size and colour component count, from its baseline or progressive frame header. */
function jpegFrame(bytes: Buffer): { width: number; height: number; components: number } {
  for (let i = 2; i < bytes.length - 9; ) {
    assert.equal(bytes[i], 0xff, "JPEG marker");
    const marker = bytes[i + 1]!;
    if (marker === 0xc0 || marker === 0xc2) return { width: bytes.readUInt16BE(i + 7), height: bytes.readUInt16BE(i + 5), components: bytes[i + 9]! };
    i += 2 + bytes.readUInt16BE(i + 2);
  }
  throw new Error("no frame header");
}

describe("homepage showcase: found by selfie and by bib (P6-045)", () => {
  it("keeps the heading and says both ways a runner is found", () => {
    assert.ok(section.length > 0);
    assert.match(section, /<h2 id="showcase-title">Every frame you are in<\/h2>/);
    assert.match(section, /<p className="lead">We read the number on your chest in every photo from the course\. Bib hidden\? A selfie finds your face\.<\/p>/);
    assert.deepEqual(SHOWCASE_FINDS.map((f) => [f.key, f.label, f.value, f.note]), [
      ["face", "By selfie", "Match", "Found from your selfie"],
      ["bib", "By bib number", "471", "Read off your chest"],
    ]);
    // The second sentence is the photo discovery page's own line, not a new claim.
    assert.match(read("src/app/photo-discovery/page.tsx"), /Bib hidden\? A selfie finds your face\./);
  });

  it("shows one colour photo, described once, with its zoomed copies hidden from screen readers", () => {
    assert.equal(SHOWCASE_PHOTO.src, "/img/home/showcase/two-runners.jpg");
    assert.match(SHOWCASE_PHOTO.alt, /bibs 1190 and 471/);
    const frame = jpegFrame(readFileSync(join(WEB, "public", SHOWCASE_PHOTO.src)));
    assert.deepEqual(frame, { width: SHOWCASE_PHOTO.width, height: SHOWCASE_PHOTO.height, components: 3 });
    assert.match(section, /<img src=\{SHOWCASE_PHOTO\.src\} width=\{SHOWCASE_PHOTO\.width\} height=\{SHOWCASE_PHOTO\.height\} alt=\{SHOWCASE_PHOTO\.alt\} loading="lazy"/);
    assert.match(section, /<span className="hm-find__zoom" aria-hidden="true">\s*<span className="hm-find__crop"><img [^>]*alt="" loading="lazy"/);
    assert.match(section, /<span key=\{find\.key\} className="hm-find__line" style=\{findLine\(find\)\} aria-hidden="true" \/>/);
    assert.match(rule(".hm-find__photo"), /aspect-ratio: 1500 \/ 1042/);
    // In colour (P6-042): no filter or tint anywhere in the section.
    for (const line of css.split("\n").filter((l) => /\.hm-(find|showcase)/.test(l))) assert.doesNotMatch(line, /filter|grayscale|mix-blend/, line);
  });

  it("draws the hero's detection box, not a new shape", () => {
    for (const find of SHOWCASE_FINDS) assert.deepEqual(findCorners(find), faceCorners(SHOWCASE_PHOTO, find.box));
    const corner = page.slice(page.indexOf("function FindCorner"));
    const hero = read("src/components/HeroSlideshow.tsx");
    for (const d of ["M10 60V30q0-20 20-20h30", "M90 40v30q0 20-20 20H40"]) {
      assert.ok(corner.includes(d), d);
      assert.ok(hero.includes(d) || read("src/lib/hero-slides.ts").includes(d), `${d} is the hero's path`);
    }
    assert.match(corner, /className=\{`hm-face hm-face--\$\{corner\}`\}[^>]*aria-hidden="true"/);
    assert.match(corner, /vectorEffect="non-scaling-stroke"/);
    // A stroke of about 6% of the box, as in the hero, with a dark edge so it shows on a light photo.
    assert.match(rule(".hm-find"), /--find-stroke: clamp\(4px, 0\.65cqw, 8\.5px\)/);
    assert.match(rule(".hm-find .hm-face path"), /stroke-width: var\(--find-stroke\)/);
    assert.match(rule(".hm-find .hm-face .hm-find__edge"), /stroke: var\(--color-ink\); stroke-width: calc\(var\(--find-stroke\) \+ 3px\)/);
    assert.match(rule(".hm-showcase__box"), /container-type: inline-size/);
    // On the paper ground the tile's top-left corner is ink; the bottom-right stays lime.
    assert.match(rule(".hm-find__zoom > .hm-face--tl path"), /stroke: var\(--color-ink\)/);
  });

  it("keeps every box inside the photo, and each zoom on its own box", () => {
    assert.equal(SHOWCASE_FINDS.length, 2);
    const { width, height } = SHOWCASE_PHOTO;
    for (const find of SHOWCASE_FINDS) {
      const [cx, cy, size] = find.box;
      const half = size / 2;
      assert.ok(cx - half > 0 && cx + half < 100, `${find.key} box is inside the photo's width`);
      assert.ok(cy - (half * width) / height > 0 && cy + (half * width) / height < 100, `${find.key} box is inside the photo's height`);
      const [x, y, side] = find.zoom;
      assert.ok(x >= 0 && y >= 0 && x + side <= width && y + side <= height, `${find.key} zoom is inside the photo`);
      const px = (cx / 100) * width;
      const py = (cy / 100) * height;
      // The box's centre sits in the middle third of its zoom.
      assert.ok(Math.abs(px - (x + side / 2)) < side / 6 && Math.abs(py - (y + side / 2)) < side / 6, `${find.key} zoom is centred on its box`);
      const style = zoomStyle(find);
      assert.ok(Math.abs(num(style.width) - (width / side) * 100) < 0.01);
      assert.ok(Math.abs(num(style.left) + (x / side) * 100) < 0.01 && Math.abs(num(style.top) + (y / side) * 100) < 0.01);
      // The line starts just right of the box, at its middle.
      const line = findLine(find);
      assert.ok(num(line.left) > cx + half && num(line.left) < cx + half + 2);
      assert.equal(num(line.top), cy);
    }
    // Top to bottom, far enough apart that the two rows of words never meet beside the photo.
    assert.ok(SHOWCASE_FINDS[1]!.box[1] - SHOWCASE_FINDS[0]!.box[1] > 40);
  });

  it("puts each zoom level with its box, and stacks them under the photo on phones", () => {
    assert.match(section, /<li key=\{find\.key\} className="hm-find__item" style=\{\{ top: find\.box\[1\] \+ "%" \}\}>/);
    assert.match(section, /<ul className="hm-find__list" role="list">/);
    assert.match(rule(".hm-find__photo"), /grid-column: span 8/);
    assert.match(rule(".hm-find__list"), /grid-column: span 4; position: relative/);
    assert.match(rule(".hm-find__item"), /position: absolute;[^}]*transform: translateY\(-50%\)/);
    assert.match(rule(".hm-find__item::before"), /width: calc\(var\(--gap-columns\) \+ 12px\)/);
    // The big word never breaks in two, and shrinks with the column.
    assert.match(rule(".hm-find__value"), /clamp\(2\.25rem, 7\.2cqw - 1\.15rem, 4\.75rem\)[^}]*white-space: nowrap/);
    const phone = css.slice(css.indexOf("@media (max-width: 60rem)"));
    assert.match(phone, /\.hm-find \{ display: block;/);
    assert.match(phone, /\.hm-find__line, \.hm-find__item::before \{ display: none; \}/);
    assert.match(phone, /\.hm \.hm-find__item \{ position: static; transform: none;/);
  });

  it("names the photo's source, and says the boxes are an illustration", () => {
    assert.match(lib, /"Men Running" by RUN 4 FFWPU on Pexels \(photo 2567036\)/);
    assert.match(lib, /illustration[\s\S]*nothing on the page reads or matches anything/);
    // No face code, upload or network call: the section is static markup.
    assert.doesNotMatch(lib, /fetch\(|use client|rekognition/i);
    assert.doesNotMatch(section, /<form|<input|onClick|href=/);
    // The Pexels licence needs no credit, and the earlier bib photo is no longer on the homepage.
    const credits = page.slice(page.indexOf("function PhotoCredits"), page.indexOf("function FindCorner"));
    assert.doesNotMatch(credits, /Pexels|Marie-Lan Nguyen/);
    assert.doesNotMatch(page, /bib-read\.jpg/);
  });
});
