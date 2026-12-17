import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path: string) => readFileSync(new URL(`../src/${path}`, import.meta.url), "utf8");

test("the photo discovery page uses the information layout; About and For organizers the round 31 layout", () => {
  assert.match(read("app/photo-discovery/page.tsx"), /<InfoPage\b/);
  // P6-035: About and For organizers are built from the round 31 boards (tests/public-pages.test.ts).
  for (const page of ["app/about/page.tsx", "app/organizers/page.tsx"]) {
    assert.match(read(page), /<div className="hm hm-pub">\s*<PublicHeader current="[a-z]+" \/>\s*<main className="hm-pub-main" id="main-content">/, page);
  }
  for (const page of ["app/about/page.tsx", "app/organizers/page.tsx", "app/photo-discovery/page.tsx"]) {
    assert.match(read(page), /export const metadata = \{\s*title: "[^"]+ · Fotosho"/, page);
  }
  // The layout gives the skip link its target.
  assert.match(read("components/InfoPage.tsx"), /<main className="directory-main info-page" id="main-content">/);
});

test("the footer links every public information page, and the header links the main ones", () => {
  const chrome = read("components/PublicChrome.tsx");
  for (const href of ["/about", "/organizers", "/photo-discovery", "/privacy", "/terms", "/contact"]) {
    assert.match(chrome.slice(chrome.indexOf("export function PublicFooter")), new RegExp(`href="${href}"`), href);
  }
  const header = chrome.slice(chrome.indexOf("export function PublicHeader"), chrome.indexOf("export function PublicFooter"));
  assert.match(header, /href="\/organizers"/);
  assert.match(header, /href="\/about"/);
});

test("photo discovery states the owner's retention and review rules as the privacy policy does", () => {
  const page = read("app/photo-discovery/page.tsx");
  const privacy = read("app/privacy/page.tsx");
  for (const rule of ["deleted within 24 hours", "when its gallery closes or 90 days after the event, whichever comes first"]) {
    assert.ok(page.includes(rule), rule);
    assert.ok(privacy.includes(rule), rule);
  }
  // Runners sign in with their registered email, not their bib number.
  assert.match(page, /Enter the email you registered with/);
  assert.doesNotMatch(page, /Enter your bib number/);
});

test("the pages promise only what works today: no prepaid downloads, photos shown once published", () => {
  const pages = ["app/about/page.tsx", "app/organizers/page.tsx", "app/photo-discovery/page.tsx"].map(read).join("\n");
  // P6-035: the one mention allowed is the round 31 fee line, which leaves Prepaid's fee open.
  const FEE_LINE = "<li>Free and Prepaid galleries: still being decided.</li>";
  assert.ok(read("app/organizers/page.tsx").includes(FEE_LINE));
  assert.doesNotMatch(pages.replace(FEE_LINE, ""), /prepaid/i);
  assert.doesNotMatch(pages, /right away/);
  // The course's publish stage, and runners see photos once they are published.
  assert.match(read("app/organizers/page.tsx"), /<h3>Publish<\/h3><p>Runners sign in with an emailed code\.<\/p>/);
  assert.match(read("app/about/page.tsx"), /Runners see photos the moment they’re published\./);
});

test("the About us page has a mission, the reason Fotosho exists, values and a way to get in touch", () => {
  const page = read("app/about/page.tsx");
  for (const id of ["mission", "why", "what", "values", "contact"]) assert.match(page, new RegExp(`id="${id}"`), id);
  assert.match(page, /title: "About us · Fotosho"/);
  assert.match(page, /description:/);
  // The contact details come from the one place they are kept, and the new-tab link says so.
  assert.match(page, /from "\.\.\/\.\.\/lib\/contact\.ts"/);
  assert.match(page, /<span className="visually-hidden"> \(opens in a new tab\)<\/span>/);
  // The same retention rule as the privacy policy.
  assert.ok(read("app/privacy/page.tsx").includes("deleted within 24 hours"));
  assert.ok(page.includes("Selfies are deleted within 24 hours."));
});
