import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  CENTRED,
  clampPosition,
  coverBox,
  coverOutputSize,
  coverScale,
  coverSource,
  dragPosition,
  MAX_ZOOM,
} from "../src/lib/cover-crop.ts";

const close = (actual: number, expected: number) => assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} ≠ ${expected}`);

test("at zoom 1 the picture just covers the 12:5 frame", () => {
  assert.deepEqual(coverScale(2400, 1000, 1), { width: 1, height: 1 });
  const tall = coverScale(3000, 4000, 1); // portrait: full width, taller than the frame
  close(tall.width, 1);
  close(tall.height, 2.4 / 0.75);
  const wide = coverScale(6000, 1000, 1); // panorama: full height, wider than the frame
  close(wide.width, 2.5);
  close(wide.height, 1);
  assert.deepEqual(coverScale(2400, 1000, 2), { width: 2, height: 2 });
});

test("the framed part matches the picture's position on screen", () => {
  const image = { width: 4000, height: 3000 };
  const centred = coverSource(image, CENTRED);
  close(centred.width, 4000);
  close(centred.height, 4000 / 2.4);
  close(centred.y, (3000 - 4000 / 2.4) / 2);
  const top = coverSource(image, { zoom: 1, x: 0.5, y: 0 });
  close(top.y, 0);
  const bottom = coverSource(image, { zoom: 1, x: 0.5, y: 1 });
  close(bottom.y + bottom.height, 3000);
  // Zoom 2 frames half the width; x = 1 puts the frame on the right edge.
  const right = coverSource(image, { zoom: 2, x: 1, y: 0.5 });
  close(right.width, 2000);
  close(right.x + right.width, 4000);
  // The on-screen box shows the same region: its left edge is -x × spare width.
  const box = coverBox(image, { zoom: 2, x: 1, y: 0.5 });
  close(box.width, 200);
  close(box.left, -100);
  close(-box.left / box.width, right.x / image.width);
});

test("dragging moves the picture with the pointer and stops at its edges", () => {
  const image = { width: 2400, height: 2000 }; // taller than the frame: only vertical room
  const frame = { width: 600, height: 250 };
  const spare = (coverScale(2400, 2000, 1).height - 1) * frame.height;
  const down = dragPosition(CENTRED, image, frame, 0, spare / 4);
  close(down.y, 0.25); // dragging down shows more of the top
  assert.equal(down.x, 0.5); // no horizontal room: x stays
  assert.equal(dragPosition(CENTRED, image, frame, 0, 10_000).y, 0);
  assert.equal(dragPosition(CENTRED, image, frame, 0, -10_000).y, 1);
});

test("positions are clamped, and bad values fall back to the centre", () => {
  assert.deepEqual(clampPosition({ zoom: 9, x: -1, y: 2 }), { zoom: MAX_ZOOM, x: 0, y: 1 });
  assert.deepEqual(clampPosition({ zoom: 0, x: Number.NaN, y: Number.POSITIVE_INFINITY }), { zoom: 1, x: 0.5, y: 0.5 });
  assert.deepEqual(clampPosition({ zoom: Number.NaN, x: 0.3, y: 0.7 }), { zoom: 1, x: 0.3, y: 0.7 });
});

test("the saved cover is 2400 × 1000 at most, never enlarged, smaller on each retry", () => {
  assert.deepEqual(coverOutputSize(6000), { width: 2400, height: 1000 });
  assert.deepEqual(coverOutputSize(1200), { width: 1200, height: 500 });
  assert.deepEqual(coverOutputSize(6000, 1), { width: 1800, height: 750 });
  assert.deepEqual(coverOutputSize(1, 0), { width: 12, height: 5 });
});

test("the branding page frames covers in the browser and has no phone-crop checkbox", () => {
  const workspace = readFileSync(
    new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/details/branding/BrandingWorkspace.tsx", import.meta.url),
    "utf8",
  );
  assert.match(workspace, /<CoverEditor\b/);
  assert.doesNotMatch(workspace, /Show phone crop/);
  const editor = readFileSync(new URL("../src/components/CoverEditor.tsx", import.meta.url), "utf8");
  // The upload goes through the same server action with the same fields.
  for (const field of ['name="organizationId"', 'name="eventId"', 'name="kind" value="cover"', 'name="file"']) {
    assert.ok(editor.includes(field), field);
  }
  const page = readFileSync(
    new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/details/branding/page.tsx", import.meta.url),
    "utf8",
  );
  assert.match(page, /branding\/cover\$\{fresh\}/);
});
