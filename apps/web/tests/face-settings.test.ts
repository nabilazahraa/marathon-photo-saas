import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { FACE_ATTESTATION_POINTS, FACE_ATTESTATION_VERSION, faceSettingsBody } from "../src/lib/face-attestation.ts";
import { NOTICES } from "../src/lib/notices.ts";
import { eventNav, eventSettingsTabs } from "../src/lib/roles.ts";

describe("face settings (P4-004 part 2)", () => {
  it("sends the attestation version only when turning on, and only after the tick", () => {
    assert.deepEqual(faceSettingsBody("on", true), {
      indexingEnabled: true,
      searchEnabled: true,
      attestationVersion: FACE_ATTESTATION_VERSION,
    });
    assert.throws(() => faceSettingsBody("on", false), /attestation required/);
    assert.deepEqual(faceSettingsBody("search-off", false), { indexingEnabled: true, searchEnabled: false });
    assert.deepEqual(faceSettingsBody("search-on", false), { indexingEnabled: true, searchEnabled: true });
    assert.deepEqual(faceSettingsBody("off", true), { indexingEnabled: false, searchEnabled: false });
  });

  it("keeps the version in the API's format and states the deletion rule", () => {
    assert.match(FACE_ATTESTATION_VERSION, /^[A-Za-z0-9._-]{1,64}$/);
    assert.ok(FACE_ATTESTATION_POINTS.some((point) => /90 days/.test(point) && /cannot be undone/.test(point)));
    assert.ok(!/@/.test(NOTICES.face_search_off));
  });

  it("shows the face search page to owners and admins only", () => {
    for (const role of ["owner", "admin"] as const) {
      assert.ok(eventSettingsTabs(role, "/e").some((item) => item.href === "/e/face-search"));
    }
    for (const role of ["photographer", "billing", "viewer"] as const) {
      assert.ok(!eventSettingsTabs(role, "/e").some((item) => item.href === "/e/face-search"));
      assert.ok(!eventNav(role, "/e").some((item) => [item.href, ...(item.also ?? [])].includes("/e/face-search")));
    }
  });
});
