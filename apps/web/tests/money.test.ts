import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { formatMinor } from "../src/components/format.ts";
import { createApiClient } from "../src/lib/api-client.ts";
import type { Usage } from "../src/lib/types.ts";

describe("exact monetary display", () => {
  for (const [minor, display] of [
    ["0", "0.00"], ["1", "0.01"], ["99", "0.99"], ["100", "1.00"],
    ["12345", "123.45"], ["54321", "543.21"],
    ["9007199254740993", "90071992547409.93"],
    ["9223372036854775807", "92233720368547758.07"],
    ["18446744073709551614", "184467440737095516.14"],
  ]) {
    it(`formats ${minor} minor units exactly`, () => {
      assert.equal(formatMinor(minor!, "PKR"), `PKR ${display}`);
    });
  }
  it("keeps an absent estimate distinct from zero", () => {
    assert.equal(formatMinor(null, "PKR"), "—");
  });
  it("preserves API JSON strings before formatting", async () => {
    const client = createApiClient({ baseUrl: "https://api.example.invalid", token: "synthetic-test-token",
      fetchImpl: async () => new Response('{"estimatedOverageMinor":"9223372036854775807"}',
        { headers: { "Content-Type": "application/json" } }),
    });
    const usage = await client.get<Usage>("/v1/organizer/events/synthetic/usage");
    assert.equal(usage.estimatedOverageMinor, "9223372036854775807");
    assert.equal(formatMinor(usage.estimatedOverageMinor, "PKR"), "PKR 92233720368547758.07");
  });
});
