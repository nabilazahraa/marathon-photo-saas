import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { GALLERY_KEYS, SELFIE_KEYS, SIGN_IN_KEYS, eventPageTarget } from "../src/lib/legacy-redirect.ts";

const EVENT = "13000000-0000-4000-8000-000000000001";

describe("old runner addresses redirect to the event page (P4-010)", () => {
  it("keeps only the sign-in keys", () => {
    assert.equal(
      eventPageTarget(EVENT, { step: "code", error: "refused", notice: "signed_out", next: "https://example.invalid" }, SIGN_IN_KEYS),
      `/events/${EVENT}?step=code&error=refused&notice=signed_out`,
    );
  });

  it("keeps the gallery cursor and order messages", () => {
    assert.equal(eventPageTarget(EVENT, { cursor: "abc_1", e: "wrong_event", step: "code" }, GALLERY_KEYS), `/events/${EVENT}?cursor=abc_1&e=wrong_event`);
  });

  it("renames the selfie keys and opens the panel", () => {
    assert.equal(
      eventPageTarget(EVENT, { n: "enrolled", c: "3", e: "invalid", a: "k1", x: "1" }, SELFIE_KEYS, "#selfie"),
      `/events/${EVENT}?fn=enrolled&fe=invalid&fc=3&fa=k1#selfie`,
    );
  });

  it("drops repeated, missing and over-long values and encodes the rest", () => {
    assert.equal(eventPageTarget(EVENT, { step: ["code", "x"], error: "e".repeat(513) }, SIGN_IN_KEYS), `/events/${EVENT}`);
    assert.equal(eventPageTarget(EVENT, { notice: "a&b=c#d" }, SIGN_IN_KEYS), `/events/${EVENT}?notice=a%26b%3Dc%23d`);
    assert.equal(eventPageTarget(EVENT, {}, GALLERY_KEYS), `/events/${EVENT}`);
  });
});
