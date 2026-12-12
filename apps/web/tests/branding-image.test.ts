import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  BRANDING_MAX_EDGE,
  BRANDING_MAX_PIXELS,
  BRANDING_TARGET_BYTES,
  MAX_ATTEMPTS,
  brandingFileName,
  isBrandingType,
  needsRedraw,
  qualitiesFor,
  redrawSize,
} from "../src/lib/branding-image.ts";
import { FormError } from "../src/lib/forms.ts";
import { ERRORS, errorCodeFor, type ErrorCode } from "../src/lib/notices.ts";

describe("branding image preparation", () => {
  it("accepts only the three types the API takes", () => {
    for (const type of ["image/png", "image/jpeg", "image/webp"]) assert.ok(isBrandingType(type));
    for (const type of ["image/heic", "image/gif", "image/svg+xml", "", "image/jpg"]) assert.equal(isBrandingType(type), false);
  });

  it("always redraws JPEGs (drops multi-picture data) and redraws others only when too big", () => {
    assert.equal(needsRedraw("image/jpeg", 10_000, 100, 100), true);
    assert.equal(needsRedraw("image/png", 10_000, 100, 100), false);
    assert.equal(needsRedraw("image/webp", BRANDING_TARGET_BYTES, 4000, 4000), false);
    assert.equal(needsRedraw("image/png", BRANDING_TARGET_BYTES + 1, 100, 100), true);
    assert.equal(needsRedraw("image/webp", 10_000, 5000, 4000), true);
  });

  it("stays under the API limits with room to spare", () => {
    assert.ok(BRANDING_TARGET_BYTES < 2 * 1024 * 1024);
    assert.ok(BRANDING_MAX_EDGE * BRANDING_MAX_EDGE <= BRANDING_MAX_PIXELS);
  });

  it("caps the longest side and the pixel count, and never enlarges", () => {
    const phone = redrawSize(8064, 6048, 0); // a 48-megapixel phone photo
    assert.equal(Math.max(phone.width, phone.height), BRANDING_MAX_EDGE);
    assert.ok(phone.width * phone.height <= BRANDING_MAX_PIXELS);
    assert.ok(Math.abs(phone.width / phone.height - 8064 / 6048) < 0.01);
    assert.deepEqual(redrawSize(800, 600, 0), { width: 800, height: 600 });
    const panorama = redrawSize(20000, 900, 0);
    assert.equal(panorama.width, BRANDING_MAX_EDGE);
    assert.ok(panorama.height >= 1);
  });

  it("shrinks each further attempt and never reaches zero", () => {
    let previous = redrawSize(4000, 3000, 0);
    for (let attempt = 1; attempt < MAX_ATTEMPTS; attempt += 1) {
      const next = redrawSize(4000, 3000, attempt);
      assert.ok(next.width < previous.width && next.height < previous.height);
      previous = next;
    }
    assert.deepEqual(redrawSize(1, 1, MAX_ATTEMPTS), { width: 1, height: 1 });
  });

  it("uses qualities for JPEG and WebP only, and a fixed file name", () => {
    assert.deepEqual([...qualitiesFor("image/png")], [undefined]);
    assert.ok(qualitiesFor("image/jpeg").every((q) => q !== undefined && q > 0 && q <= 1));
    assert.equal(brandingFileName("image/jpeg"), "branding.jpg");
    assert.equal(brandingFileName("image/png"), "branding.png");
    assert.equal(brandingFileName("image/webp"), "branding.webp");
  });
});

describe("branding upload errors", () => {
  it("shows the specific reason a form error names, and falls back to invalid", () => {
    assert.equal(errorCodeFor(new FormError("x", "image_too_large")), "image_too_large");
    assert.equal(errorCodeFor(new FormError("x", "image_type")), "image_type");
    assert.equal(errorCodeFor(new FormError("x", "image_unreadable")), "image_unreadable");
    assert.equal(errorCodeFor(new FormError("x")), "invalid");
    // Codes are typed; the runtime check still guards anything that slips past the types.
    assert.equal(errorCodeFor(new FormError("x", "not_a_code" as ErrorCode)), "invalid");
    assert.equal(errorCodeFor(new FormError("x", "toString" as ErrorCode)), "invalid");
  });

  it("has fixed messages for each branding error", () => {
    assert.match(ERRORS.image_too_large, /2 MB/);
    assert.match(ERRORS.image_type, /PNG, JPEG or WebP/);
    assert.match(ERRORS.image_unreadable, /could not be read/);
  });
});
