import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { FormError, email } from "../src/lib/forms.ts";
import { NOTICES } from "../src/lib/notices.ts";

function form(value: string | null) {
  const data = new FormData();
  if (value !== null) data.set("email", value);
  return data;
}

describe("roster email correction (P4-004)", () => {
  it("trims a plausible email and leaves normalization to the API", () => {
    assert.equal(email(form("  Runner@Example.INVALID "), "email"), "Runner@Example.INVALID");
  });

  it("refuses empty, malformed and oversized values before calling the API", () => {
    for (const value of [null, "", "   ", "no-at-sign", "two@@example.invalid", "a b@example.invalid", `${"x".repeat(310)}@example.invalid`]) {
      assert.throws(() => email(form(value), "email"), FormError);
    }
  });

  it("uses a fixed notice that never echoes an address", () => {
    assert.ok(!/@/.test(NOTICES.email_changed));
  });

  it("says the email correction also clears face data, and has a face-cleared notice", () => {
    assert.match(NOTICES.email_changed, /enrolled face were cleared/);
    assert.match(NOTICES.face_cleared, /consent and photos already found stay/);
    assert.match(NOTICES.face_none, /Nothing changed/);
    assert.match(NOTICES.email_changed, /photos found by face are hidden/);
  });
});
