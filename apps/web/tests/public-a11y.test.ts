import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

const WEB = fileURLToPath(new URL("..", import.meta.url));

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : path.endsWith(".tsx") ? [path] : [];
  });
}

describe("public page accessibility (P4-002, NFR-UX-02)", () => {
  it("starts the public header with a skip link to the main content", () => {
    // A source check: next/link does not load outside the Next.js runtime.
    const source = readFileSync(join(WEB, "src/components/PublicChrome.tsx"), "utf8");
    const header = source.slice(source.indexOf("export function PublicHeader"), source.indexOf("export function PublicFooter"));
    assert.match(header, /return \(\s*<>\s*(\{\/\*[^*]*\*\/\}\s*)?<a className="skip-link" href="#main-content">Skip to content<\/a>\s*<header/);
  });

  it("gives the skip link a target on every page that uses the public header", () => {
    // Every use, with or without options (the homepage and event page put it on their photo).
    const users = sources(join(WEB, "src")).filter((path) => /<PublicHeader\b[^>]*\/>/.test(readFileSync(path, "utf8")));
    // P4-010 folded the runner sign-in, gallery and selfie pages into the event page.
    assert.ok(users.length >= 6, `expected the public pages, found ${users.length}`);
    for (const path of users) {
      const source = readFileSync(path, "utf8");
      // A page whose main element lives in a child view (OrdersView) also counts.
      const view = /<OrdersView\b/.test(source) ? readFileSync(join(WEB, "src/app/participant/orders/OrdersView.tsx"), "utf8") : "";
      assert.match(source + view, /id="main-content"/, `${path} has no main-content target`);
    }
  });
});
