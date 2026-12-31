import assert from "node:assert/strict";
import { describe, it } from "node:test";
import config from "../next.config.ts";

// P6-066: a plain form post (scripts off, or not loaded yet) must carry this site's origin.
describe("site-wide referrer policy", () => {
  it("tells other sites nothing, and lets the site's own form posts name their origin", async () => {
    const rules = await config.headers!();
    const site = rules.find((rule) => rule.source === "/:path*");
    assert.equal(site?.headers.find((header) => header.key === "Referrer-Policy")?.value, "same-origin");
    // A later rule wins for the same header, so no page may set it back.
    for (const rule of rules) {
      if (rule === site) continue;
      assert.ok(!rule.headers.some((header) => header.key.toLowerCase() === "referrer-policy"), rule.source);
    }
  });

  it("keeps Next's cross-site check on server actions: no extra origins are allowed", () => {
    const actions = config.experimental?.serverActions;
    assert.ok(actions);
    assert.equal(actions.allowedOrigins, undefined);
  });
});
