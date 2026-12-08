import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { formatSignedMinor, majorToMinor } from "../src/lib/payouts.ts";

describe("payout amounts", () => {
  it("converts major units to minor-unit strings exactly", () => {
    assert.equal(majorToMinor("1500"), "150000");
    assert.equal(majorToMinor("1500.5"), "150050");
    assert.equal(majorToMinor("1,500.05"), "150005");
    assert.equal(majorToMinor(" 0.01 "), "1");
    assert.equal(majorToMinor("999999999999999.99"), "99999999999999999");
  });

  it("refuses zero, negatives, extra decimals and non-numbers", () => {
    for (const value of ["0", "0.00", "-5", "1.234", "abc", "", "1e3", null, undefined, 5]) {
      assert.equal(majorToMinor(value), null, String(value));
    }
  });

  it("formats signed balances", () => {
    assert.equal(formatSignedMinor("150005", "PKR"), "PKR 1,500.05");
    assert.equal(formatSignedMinor("-50", "PKR"), "-PKR 0.50");
    assert.equal(formatSignedMinor("0", "USD"), "USD 0.00");
  });
});
