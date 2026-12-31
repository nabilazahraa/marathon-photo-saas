import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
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

// Plain posts now work, so a question asked only by script must not be skippable before it loads.
describe("confirmations before the script is ready", () => {
  const src = new URL("../src/", import.meta.url);
  const files = readdirSync(src, { recursive: true, encoding: "utf8" })
    .filter((file) => file.endsWith(".tsx"))
    .map((file) => ({ file: file.replaceAll("\\", "/"), text: readFileSync(new URL(file.replaceAll("\\", "/"), src), "utf8") }));
  const asks = files.filter(({ text }) => /window\.confirm\(/.test(text) || (/showModal\(/.test(text) && /type="submit"/.test(text)));

  it("covers every form whose question is asked by script", () => {
    assert.deepEqual(asks.map(({ file }) => file).sort(), [
      "app/dashboard/o/[orgId]/events/[eventId]/photos/PhotoLibrary.tsx",
      "app/events/[eventId]/me/GalleryShopView.tsx",
      "components/ConfirmDialog.tsx",
    ]);
    for (const { file, text } of asks) assert.match(text, /useScriptReady\(\)/, file);
  });

  it("keeps the asking buttons disabled until then", () => {
    const text = (end: string) => asks.find(({ file }) => file.endsWith(end))!.text;
    assert.equal((text("ConfirmDialog.tsx").match(/type="submit"\s+disabled=\{!ready\}/g) ?? []).length, 2);
    assert.match(text("PhotoLibrary.tsx"), /disabled=\{disabled \|\| \(text !== null && !ready\)\}/);
    assert.match(text("PhotoLibrary.tsx"), /disabled=\{!ready \|\| \(text\.check !== null && !checked\)\}/);
    assert.match(text("GalleryShopView.tsx"), /disabled=\{!scriptReady\}\s+aria-label=\{`This isn't me/);
    assert.match(readFileSync(new URL("lib/script-ready.ts", src), "utf8"), /useSyncExternalStore\(never, \(\) => true, \(\) => false\)/);
  });
});
