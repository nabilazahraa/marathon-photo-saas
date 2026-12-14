import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  CENTRED,
  clampPosition,
  COVER_FRAME,
  dragPosition,
  drawRect,
  frameBox,
  frameScale,
  LOGO_FRAME,
  MAX_ZOOM,
  movable,
  outputSize,
} from "../src/lib/cover-crop.ts";

const close = (actual: number, expected: number) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} ≠ ${expected}`);

test("a cover fills the 12:5 frame at zoom 1; a logo fits inside its square", () => {
  assert.deepEqual(frameScale({ width: 2400, height: 1000 }, 1, COVER_FRAME), { width: 1, height: 1 });
  const portrait = frameScale({ width: 3000, height: 4000 }, 1, COVER_FRAME);
  close(portrait.width, 1);
  close(portrait.height, 2.4 / 0.75);
  const panorama = frameScale({ width: 6000, height: 1000 }, 1, COVER_FRAME);
  close(panorama.width, 2.5);
  close(panorama.height, 1);
  // A wide logo fits the square's width with space above and below.
  const wideLogo = frameScale({ width: 2000, height: 1000 }, 1, LOGO_FRAME);
  close(wideLogo.width, 1);
  close(wideLogo.height, 0.5);
  const tallLogo = frameScale({ width: 500, height: 1000 }, 2, LOGO_FRAME);
  close(tallLogo.width, 1);
  close(tallLogo.height, 2);
});

test("the saved picture is drawn exactly where the screen shows it", () => {
  const image = { width: 4000, height: 3000 };
  const top = drawRect(image, { zoom: 1, x: 0.5, y: 0 }, COVER_FRAME, { width: 2400, height: 1000 });
  close(top.x, 0);
  close(top.y, 0);
  close(top.width, 2400);
  close(top.height, 2400 * 0.75);
  const bottom = drawRect(image, { zoom: 1, x: 0.5, y: 1 }, COVER_FRAME, { width: 2400, height: 1000 });
  close(bottom.y + bottom.height, 1000);
  // Zoom 2 on the right edge: the picture's right edge meets the canvas's right edge.
  const right = drawRect(image, { zoom: 2, x: 1, y: 0.5 }, COVER_FRAME, { width: 2400, height: 1000 });
  close(right.x + right.width, 2400);
  const box = frameBox(image, { zoom: 2, x: 1, y: 0.5 }, COVER_FRAME);
  close(box.left, -100);
  close(right.x / 2400, box.left / 100);
  // A wide logo, centred, sits in the middle of the square with clear space above and below.
  const logo = drawRect({ width: 2000, height: 1000 }, CENTRED, LOGO_FRAME, { width: 800, height: 800 });
  close(logo.x, 0);
  close(logo.y, 200);
  close(logo.height, 400);
});

test("dragging moves the picture with the pointer and stops at the edges", () => {
  const image = { width: 2400, height: 2000 }; // taller than the cover frame: vertical room only
  const frame = { width: 600, height: 250 };
  const spare = (frameScale(image, 1, COVER_FRAME).height - 1) * frame.height;
  const down = dragPosition(CENTRED, image, frame, COVER_FRAME, 0, spare / 4);
  close(down.y, 0.25); // dragging down shows more of the top
  assert.equal(down.x, 0.5);
  assert.equal(dragPosition(CENTRED, image, frame, COVER_FRAME, 0, 10_000).y, 0);
  assert.equal(dragPosition(CENTRED, image, frame, COVER_FRAME, 0, -10_000).y, 1);
  // A logo smaller than its tile follows the pointer too: dragging down moves it down.
  const logo = { width: 2000, height: 1000 };
  const tile = { width: 200, height: 200 };
  const moved = dragPosition(CENTRED, logo, tile, LOGO_FRAME, 0, 10);
  assert.ok(moved.y > 0.5);
  assert.ok(frameBox(logo, moved, LOGO_FRAME).top > frameBox(logo, CENTRED, LOGO_FRAME).top);
  assert.deepEqual(movable(logo, 1, LOGO_FRAME), { x: false, y: true });
});

test("positions are clamped, and bad values fall back to the centre", () => {
  assert.deepEqual(clampPosition({ zoom: 9, x: -1, y: 2 }), { zoom: MAX_ZOOM, x: 0, y: 1 });
  assert.deepEqual(clampPosition({ zoom: 0, x: Number.NaN, y: Number.POSITIVE_INFINITY }), { zoom: 1, x: 0.5, y: 0.5 });
});

test("saved sizes: cover at most 2400 × 1000, logo at most 800 × 800, never enlarged", () => {
  assert.deepEqual(outputSize({ width: 6000, height: 2500 }, CENTRED, COVER_FRAME), { width: 2400, height: 1000 });
  assert.deepEqual(outputSize({ width: 1200, height: 500 }, CENTRED, COVER_FRAME), { width: 1200, height: 500 });
  assert.deepEqual(outputSize({ width: 6000, height: 2500 }, CENTRED, COVER_FRAME, 1), { width: 1800, height: 750 });
  // Zoom 2 on a 3000-wide picture: 1500 picture pixels across the frame.
  assert.deepEqual(outputSize({ width: 3000, height: 1250 }, { zoom: 2, x: 0.5, y: 0.5 }, COVER_FRAME), { width: 1500, height: 625 });
  assert.deepEqual(outputSize({ width: 4000, height: 4000 }, CENTRED, LOGO_FRAME), { width: 800, height: 800 });
  assert.deepEqual(outputSize({ width: 300, height: 300 }, CENTRED, LOGO_FRAME), { width: 300, height: 300 });
});

test("the branding page frames both pictures in the browser and has no phone-crop checkbox", () => {
  const workspace = readFileSync(
    new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/details/branding/BrandingWorkspace.tsx", import.meta.url),
    "utf8",
  );
  assert.match(workspace, /<BrandingFramer\s+kind="cover"/);
  assert.match(workspace, /<BrandingFramer\s+kind="logo"/);
  assert.doesNotMatch(workspace, /Show phone crop/);
  const editor = readFileSync(new URL("../src/components/BrandingFramer.tsx", import.meta.url), "utf8");
  // The upload goes through the same server action with the same fields.
  for (const field of ['name="organizationId"', 'name="eventId"', 'name="kind" value={kind}', 'name="file"']) {
    assert.ok(editor.includes(field), field);
  }
  // A failed save stays inside the card instead of the dashboard error page.
  assert.match(editor, /getDerivedStateFromError/);
  const page = readFileSync(
    new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/details/branding/page.tsx", import.meta.url),
    "utf8",
  );
  assert.match(page, /branding\/cover\$\{fresh\}/);
  // The error page no longer blames image size: pictures of any size are shrunk in the browser.
  const error = readFileSync(new URL("../src/app/dashboard/error.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(error, /images must be under 2 MB/);
});

test("a failed save stays in its card, but Next's redirect after every save passes through", async () => {
  const { saveFailure } = await import("../src/lib/save-failure.ts");
  // Next's real control-flow errors (the modules next/navigation re-exports).
  const { redirect } = await import("next/dist/client/components/redirect.js");
  const { notFound } = await import("next/dist/client/components/not-found.js");
  for (const control of [() => redirect("/dashboard?notice=uploaded"), () => notFound()]) {
    let thrown: unknown;
    try {
      control();
    } catch (error) {
      thrown = error;
    }
    assert.ok(thrown, "Next throws to navigate");
    assert.throws(() => saveFailure(thrown), (error) => error === thrown);
  }
  assert.deepEqual(saveFailure(new Error("An unexpected response was received from the server.")), { failed: true });
  const editor = readFileSync(new URL("../src/components/BrandingFramer.tsx", import.meta.url), "utf8");
  assert.match(editor, /getDerivedStateFromError\(error: unknown\)[\s\S]{0,300}?return saveFailure\(error\);/);
});
