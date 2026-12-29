import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-047: four changes to the homepage on phones, approved on a canvas (owner request, 22 December
// 2026): a Menu button in the header, the three steps without their example panels, the organizer
// section set apart on a tinted band, and a heavier hero face box. All of it applies at 40rem and
// below only, so tablets and desktops stay exactly as they were.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8").replace(/\r\n/g, "\n");
const system = read("src/app/system.css");
const home = read("src/app/home.css");
const chrome = read("src/components/PublicChrome.tsx");
const menu = read("src/components/PhoneMenu.tsx");

/** The body of every `@media (max-width: 40rem) {` block in a stylesheet, joined. */
function phoneRules(css: string): string {
  const out: string[] = [];
  for (let at = css.indexOf("@media (max-width: 40rem) {"); at >= 0; at = css.indexOf("@media (max-width: 40rem) {", at + 1)) {
    let depth = 0;
    for (let i = css.indexOf("{", at); i < css.length; i++) {
      if (css[i] === "{") depth++;
      else if (css[i] === "}" && --depth === 0) { out.push(css.slice(at, i + 1)); break; }
    }
  }
  return out.join("\n");
}

/** The stylesheet with every phone block removed: what tablets and desktops read. */
const withoutPhone = (css: string) => {
  let rest = css;
  for (const block of phoneRules(css).split("\n@media").map((b, i) => (i ? "@media" + b : b))) rest = rest.replace(block, "");
  return rest;
};

describe("homepage on phones (P6-047)", () => {
  it("puts a Menu button in the header that holds the links and Staff sign in", () => {
    assert.match(chrome, /import \{ PhoneMenu \} from "\.\/PhoneMenu\.tsx";/);
    assert.match(chrome, /Staff sign in<\/Link> : null\}\s*<PhoneMenu staffSignIn=\{staffSignIn\} current=\{current\} \/>\s*<\/nav>/);
    assert.match(menu, /^"use client";/);
    assert.match(menu, /<details ref=\{menu\} className="hm-menu" onKeyDown=\{onKeyDown\}>\s*<summary className="hm-btn hm-btn--on-ink hm-btn--small">/);
    assert.match(menu, /<span className="hm-menu__open">Menu<\/span>\s*<span className="hm-menu__close">Close<\/span>/);
    const links: [string, string][] = [["/#events", "Events"], ["/organizers", "Organizers"], ["/about", "About"], ["/privacy", "Privacy"], ["/contact", "Contact"]];
    for (const [href, label] of links) {
      assert.match(menu, new RegExp(`<Link onClick=\\{close\\} href="${href}"[^>]*>${label}</Link>`), label);
    }
    // Staff sign in only where the header shows it (a runner signed in to their gallery gets neither).
    assert.match(menu, /\{staffSignIn \? <Link className="hm-btn hm-btn--on-ink" onClick=\{close\} href="\/login">Staff sign in<\/Link> : null\}/);
    // Escape closes it and puts focus back on the button; the drawn icon is hidden from screen readers.
    assert.match(menu, /event\.key !== "Escape"[\s\S]*close\(\);\s*menu\.current\.querySelector\("summary"\)\?\.focus\(\);/);
    assert.match(menu, /<svg [^>]*aria-hidden="true" focusable="false">/);
  });

  it("lists fotosho's Instagram and Facebook in the menu, where the header's marks are hidden (P6-058)", () => {
    assert.match(menu, /<div className="hm-menu__social">\s*\{SOCIAL_LINKS\.map\(/);
    assert.match(menu, /<a key=\{name\} href=\{href\} target="_blank" rel="noopener noreferrer" onClick=\{close\} aria-label=\{`Fotosho on \$\{name\} \(opens in a new tab\)`\}>/);
    assert.match(phoneRules(system), /\.hm-menu__social a \{[^}]*min-height: 44px;/);
  });

  it("shows the menu on phones only and keeps the header as it was above 40rem", () => {
    const phone = phoneRules(system);
    assert.match(phone, /\.hm-nav__social, \.hm-nav__bar > \.hm-btn \{ display: none; \}/);
    assert.match(phone, /\.hm-menu \{ display: block; margin-left: auto; \}/);
    assert.match(phone, /\.hm-menu__panel \{ position: absolute; left: 0; right: 0; top: 100%;/);
    // Outside the phone block the menu is hidden, and nothing else about it is set.
    const wide = withoutPhone(system);
    assert.match(wide, /\n\.hm-menu \{ display: none; \}\n/);
    assert.doesNotMatch(wide, /\.hm-menu(__\w+|\[open\]| >)/);
    // The menu comes after Staff sign in, so the desktop rules that pair the marks with the button still match.
    assert.match(wide, /\.hm-nav__social:has\(\+ \.hm-btn\)/);
    assert.match(wide, /\.hm-nav__social \+ \.hm-btn \{ margin-left: 0; \}/);
  });

  it("shortens the three steps on phones by dropping their example panels", () => {
    const phone = phoneRules(home);
    assert.match(phone, /\.hm-mock \{ display: none; \}/);
    assert.match(phone, /\.hm-steps__list > li \{ display: grid; grid-template-columns: auto minmax\(0, 1fr\);/);
    assert.match(phone, /\.hm-steps__title \{ display: contents; \}/);
    assert.match(phone, /\.hm-steps__n \{ grid-row: span 2; \}/);
    // The phone block comes after the 60rem block, so its gap: 0 wins over gap: var(--space-2xl).
    assert.ok(home.indexOf("@media (max-width: 40rem) {\n  .hm-steps") > home.indexOf("@media (max-width: 60rem)"));
    // The panels stay in the markup, described for screen readers, and show on wider screens.
    assert.match(read("src/app/page.tsx"), /<div className="hm-mock" role="img" aria-label="The event search finding your race, its photos live">/);
    assert.doesNotMatch(withoutPhone(home), /\.hm-mock \{ display: none/);
  });

  it("sets the organizer section apart on a tinted band with the start-line ribbon, on phones", () => {
    const phone = phoneRules(home);
    assert.match(phone, /\.hm-home \.hm-staff \{ position: relative; margin-top: var\(--section-gap-s\);[^}]*background: var\(--color-paper-3\); \}/);
    assert.match(phone, /\.hm-home \.hm-staff::before \{ content: ""; position: absolute; left: 0; right: 0; top: 0; height: var\(--space-md\); background: var\(--checker\); \}/);
    const wide = withoutPhone(home);
    assert.match(wide, /\n\.hm-staff \{ padding-block: var\(--section-gap-l\) var\(--section-gap-s\); \}/);
    assert.doesNotMatch(wide, /\.hm-staff::before|\.hm-staff \{[^}]*background/);
    // Only the homepage's section: the dashboard's staff page is also .hm-staff and can inherit this sheet.
    assert.doesNotMatch(phone, /(^|[\n,]) *\.hm-staff/);
  });

  it("makes the hero's face box heavier on phones only", () => {
    const phone = phoneRules(home);
    assert.match(phone, /\.hm-slide--faces \.hm-face path \{ stroke-width: 5\.5px; \}/);
    assert.match(phone, /\.hm-slide--faces \.hm-face \{ filter: drop-shadow\(0 0 1\.5px var\(--color-ink\)\); \}/);
    assert.match(withoutPhone(home), /\n\.hm-face path \{ stroke-width: 3\.5px; \}/);
    assert.doesNotMatch(withoutPhone(home), /\.hm-slide--faces \.hm-face/);
  });
});
