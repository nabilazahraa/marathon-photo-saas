import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { galleryModeLabel } from "../src/lib/gallery-mode-label.ts";

describe("public gallery mode label", () => {
  it("shows free, prepaid and paid", () => {
    assert.equal(galleryModeLabel("free"), "Free gallery");
    assert.equal(galleryModeLabel("prepaid"), "Prepaid gallery");
    assert.equal(galleryModeLabel("paid"), "Paid gallery");
  });

  it("reads anything unknown as paid", () => {
    for (const value of [undefined, null, "", "PREPAID", 1]) assert.equal(galleryModeLabel(value), "Paid gallery");
  });
});
