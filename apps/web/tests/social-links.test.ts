import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { SOCIAL_LINKS } from "../src/lib/social.ts";

// P6-043: white Instagram and Facebook marks (LinkedIn came off on 29 December 2026, P6-054) at the right of the public header, without
// links until the owner gives the profile addresses (owner, 22 December 2026).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");

describe("social marks in the public header (P6-043)", () => {
  it("shows Instagram and Facebook, with no address yet", () => {
    assert.deepEqual(SOCIAL_LINKS.map((link) => link.name), ["Instagram", "Facebook"]);
    assert.ok(SOCIAL_LINKS.every((link) => link.href === undefined), "the owner has not given the profile addresses");
  });

  it("puts them just before Staff sign in, in the header's white", () => {
    const chrome = read("src/components/PublicChrome.tsx");
    const header = chrome.slice(chrome.indexOf("export function PublicHeader"), chrome.indexOf("export function PublicFooter"));
    assert.match(header, /<\/ul>\s*<SocialLinks \/>\s*\{staffSignIn \?/);
    const css = read("src/app/system.css");
    assert.match(css, /\.hm-nav__social a, \.hm-nav__social span \{[^}]*color: var\(--color-on-ink\); \}/);
    assert.match(css, /\.hm-nav__social \{[^}]*margin: 0 0 0 auto;/);
  });

  it("hides marks without an address from screen readers and opens addresses in a new tab", () => {
    const chrome = read("src/components/PublicChrome.tsx");
    assert.match(chrome, /aria-hidden=\{linked \? undefined : true\}/);
    assert.match(chrome, /<a href=\{href\} target="_blank" rel="noopener noreferrer" aria-label=\{`Fotosho on \$\{name\} \(opens in a new tab\)`\}>/);
    for (const name of ["Instagram", "Facebook"]) assert.match(chrome, new RegExp(`if \\(name === "${name}"\\)`), name);
  });
});
