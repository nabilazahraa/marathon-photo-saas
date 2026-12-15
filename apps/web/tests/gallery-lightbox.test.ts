import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { LIGHTBOX_FAILED, lightboxKey, opensInPlace, shownIndex } from "../src/lib/gallery-lightbox.ts";

const click = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };
const key = (k: string, extra: Partial<{ metaKey: boolean; ctrlKey: boolean; altKey: boolean; defaultPrevented: boolean }> = {}) => ({
  key: k,
  metaKey: false,
  ctrlKey: false,
  altKey: false,
  ...extra,
});

describe("gallery pop-up rules", () => {
  it("opens the pop-up only for a plain left click; modified clicks keep the new tab", () => {
    assert.equal(opensInPlace(click), true);
    assert.equal(opensInPlace({ ...click, button: 1 }), false);
    for (const modifier of ["metaKey", "ctrlKey", "shiftKey", "altKey"] as const) {
      assert.equal(opensInPlace({ ...click, [modifier]: true }), false, modifier);
    }
  });

  it("steps with the arrows within the page and closes with Escape", () => {
    assert.equal(lightboxKey(key("Escape"), 0, 3), "close");
    assert.equal(lightboxKey(key("ArrowRight"), 0, 3), "next");
    assert.equal(lightboxKey(key("ArrowLeft"), 1, 3), "prev");
    // Not past either end.
    assert.equal(lightboxKey(key("ArrowLeft"), 0, 3), null);
    assert.equal(lightboxKey(key("ArrowRight"), 2, 3), null);
    assert.equal(lightboxKey(key("a"), 1, 3), null);
  });

  it("leaves browser shortcuts alone: no stepping with Alt, Cmd or Ctrl held", () => {
    for (const modifier of ["altKey", "metaKey", "ctrlKey"] as const) {
      assert.equal(lightboxKey(key("ArrowLeft", { [modifier]: true }), 1, 3), null, modifier);
      assert.equal(lightboxKey(key("ArrowRight", { [modifier]: true }), 1, 3), null, modifier);
    }
    assert.equal(lightboxKey(key("ArrowRight", { defaultPrevented: true }), 0, 3), null);
  });

  it("shows the pop-up only while its index names a photo on the page", () => {
    assert.equal(shownIndex(null, 3), null);
    assert.equal(shownIndex(0, 3), 0);
    assert.equal(shownIndex(2, 3), 2);
    assert.equal(shownIndex(3, 3), null);
    assert.equal(shownIndex(0, 0), null);
    assert.equal(shownIndex(-1, 3), null);
  });

  it("does not blame an expired link for every failed load", () => {
    assert.doesNotMatch(LIGHTBOX_FAILED, /expired/i);
  });
});

const cwd = fileURLToPath(new URL("..", import.meta.url));
const PREVIEW = (n: number) => `https://synthetic-previews.s3.amazonaws.com/previews/${n}.jpg?X-Amz-Signature=p`;
const photos = [1, 2, 3].map((n) => ({ photoId: `40000000-0000-4000-8000-00000000000${n}`, previewUrl: PREVIEW(n) }));

function renderLightbox(index: number, list = photos): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { GalleryLightbox } from "./src/app/events/[eventId]/me/GalleryLightbox.tsx";
    const props = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(GalleryLightbox, { ...props, onIndex() {}, onClose() {} })));
  `, JSON.stringify({ photos: list, index, classes: {} })], { cwd, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("gallery pop-up view", () => {
  it("shows the watermarked preview in a modal dialog, without sending a referrer", () => {
    const html = renderLightbox(1);
    assert.match(html, /role="dialog" aria-modal="true" aria-label="Photo 2 of 3"/);
    assert.ok(html.includes(`src="${PREVIEW(2).replace(/&/g, "&amp;")}"`));
    assert.match(html, /alt="Watermarked preview of race photo 2 of 3"/);
    assert.match(html, /referrerPolicy="no-referrer"/);
    assert.match(html, /aria-label="Close"/);
    assert.match(html, /Loading…/);
  });

  it("keeps both step buttons at the ends, marked unavailable, so focus is never dropped", () => {
    const first = renderLightbox(0);
    assert.match(first, /aria-label="Previous photo" aria-disabled="true"/);
    assert.match(first, /aria-label="Next photo" aria-disabled="false"/);
    const last = renderLightbox(2);
    assert.match(last, /aria-label="Previous photo" aria-disabled="false"/);
    assert.match(last, /aria-label="Next photo" aria-disabled="true"/);
    assert.doesNotMatch(first + last, / disabled=""/);
  });

  it("offers no step buttons for a single photo", () => {
    const html = renderLightbox(0, photos.slice(0, 1));
    assert.doesNotMatch(html, /Previous photo|Next photo/);
  });
});

describe("gallery pop-up styles", () => {
  const css = readFileSync(new URL("../src/app/events/[eventId]/me/gallery.module.css", import.meta.url), "utf8");
  const rule = (name: string) => css.match(new RegExp(`\\.${name} \\{([^}]*)\\}`))?.[1] ?? "";

  it("keeps pinch-zoom on the pop-up while stopping page scroll behind it", () => {
    assert.match(rule("lightbox"), /touch-action: pinch-zoom;/);
    assert.match(rule("lightbox"), /overscroll-behavior: contain;/);
    assert.doesNotMatch(css, /touch-action: none/);
  });

  it("never lets a thumbnail tile grow past half the grid", () => {
    assert.match(rule("grid"), /minmax\(min\(260px, calc\(50% - 7px\)\), 1fr\)/);
  });
});
