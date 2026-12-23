import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-036: the public Photo discovery, Terms and Contact pages from the owner's locked round 32
// boards (docs/design/approved/pages/photo-discovery.html, terms.html, contact.html; page-3 copies
// PublicPhotoDiscovery-koe8, PublicTerms-8her, PublicContact-mwqk).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const PAGES = { "photo-discovery": "src/app/photo-discovery/page.tsx", terms: "src/app/terms/page.tsx", contact: "src/app/contact/page.tsx" } as const;
type PageName = keyof typeof PAGES;

/** Renders the three real pages to HTML in a child process, with next/link and CSS imports stubbed. */
function renderPages(): Record<PageName, string> {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createRequire, registerHooks } from "node:module";
    import { pathToFileURL as fileUrl } from "node:url";
    const reactUrl = fileUrl(createRequire(fileUrl(process.cwd() + "/").href).resolve("react")).href;
    registerHooks({
      resolve(specifier, context, next) {
        if (specifier === "next/link") return { url: "stub:link", shortCircuit: true };
        if (specifier.endsWith(".css")) return { url: "stub:css", shortCircuit: true };
        return next(specifier, context);
      },
      load(url, context, next) {
        if (url === "stub:css") return { format: "module", source: "export default {};", shortCircuit: true };
        if (url === "stub:link") return { format: "module", shortCircuit: true, source: 'import { createElement } from "' + reactUrl + '"; export default function Link({ prefetch, ...props }) { return createElement("a", props); }' };
        return next(url, context);
      },
    });
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { pathToFileURL } = await import("node:url");
    const pages = ${JSON.stringify(PAGES)};
    const out = {};
    for (const [name, file] of Object.entries(pages)) {
      const page = await import(pathToFileURL(file).href);
      out[name] = renderToStaticMarkup(createElement(page.default));
    }
    process.stdout.write(JSON.stringify(out));
  `], { cwd: WEB, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout) as Record<PageName, string>;
}

const html = renderPages();
const text = (markup: string) => markup.replace(/<[^>]+>/g, " ").replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/\s+/g, " ");

/** Every selector of every rule, media blocks included, comments removed. */
function selectors(css: string): string[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
  return [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
}

describe("help pages, round 32 (P6-036)", () => {
  it("sit in the design system with the ink header, the compact footer and the current footer link marked", () => {
    for (const name of Object.keys(PAGES) as PageName[]) {
      const page = html[name];
      assert.match(page, /<div class="hm hm-pub"><a class="skip-link" href="#main-content">/, name);
      assert.match(page, /<main class="hm-pub-main" id="main-content">/, name);
      assert.match(page, /<header class="hm-nav">/, name);
      // Exactly one link is marked, the footer link of this page; the header has no link for it.
      assert.deepEqual([...page.matchAll(/<a href="([^"]+)" aria-current="page">/g)].map((m) => m[1]), [`/${name}`], name);
      const footer = page.slice(page.indexOf('<footer class="hm-mast">'));
      assert.ok(footer.startsWith('<footer class="hm-mast">'), name);
      assert.match(footer, new RegExp(`<a href="/${name}" aria-current="page">`), name);
      assert.doesNotMatch(page, /tag-new|>New</, name);
      assert.doesNotMatch(page, /Sample|example\.com/, name);
      // Contact has one form, the event search (P6-048); its own test pins it. The others have none.
      if (name !== "contact") assert.doesNotMatch(page, /<form/, name);
    }
    // The footer of the other public pages marks nothing unless asked.
    const chrome = read("src/components/PublicChrome.tsx");
    assert.match(chrome, /export function PublicFooter\(\{ credits, current \}: \{ credits\?: ReactNode; current\?: PublicFooterPage \}\)/);
  });

  it("Photo discovery: the read photo, the two ways, the steps to the finish and what is kept", () => {
    const page = html["photo-discovery"];
    assert.equal(page.match(/hm-btn--primary/g)?.length, 2, "one lime button in the hero, one in the closing band");
    assert.match(page, /<img src="\/img\/home\/bib-read\.jpg" width="1600" height="982" alt="A runner wearing bib 6331, mid-race, with the bib number boxed"/);
    assert.match(page, /<span class="hm-help-read__box" aria-hidden="true"><\/span><figcaption class="hm-help-read__tag">6331, read on a runner<\/figcaption>/);
    const t = text(page);
    for (const line of [
      "We read your bib, or your selfie where it’s turned on.",
      "Read when each photo is uploaded.",
      "On a runner Straight to their gallery once published",
      "On a sign, banner or marker Checked by the organizer’s team first",
      "Only strong matches Shown in your gallery",
      "Off by default Until the organizer turns it on",
      "Your selfie is deleted within 24 hours.",
      "Face data goes 90 days after the event, or sooner if its gallery closes.",
      "Selfie search only if you agree. Bib search works without it.",
      "Hide it with “This isn’t me”.",
      "A gallery of your photos, and nobody else’s",
    ]) {
      assert.ok(t.includes(line), line);
    }
    const steps = [...page.matchAll(/<li class="hm-pub-course__s[^"]*">.*?<h3>([^<]+)<\/h3><p>([^<]+)<\/p>/g)].map((m) => `${m[1]}: ${m[2]}`);
    assert.deepEqual(steps, [
      "Find your event: Open your race.",
      "Sign in: Only the code sent to your registered email opens it.",
      "See your photos: Published photos matched to your bib.",
      "Your gallery: Add a selfie for more, where it’s turned on.",
    ]);
    assert.match(page, /<a class="hm-link" href="\/privacy">Privacy policy<\/a>/);
    assert.match(page, /Photograph, cropped: <a href="https:\/\/commons\.wikimedia\.org\/wiki\/File:David_Bizet_-_Marathon_de_Paris_2014\.jpg">Marie-Lan Nguyen<\/a> \(<a href="https:\/\/creativecommons\.org\/licenses\/by\/3\.0\/">CC BY 3\.0<\/a>\), via Wikimedia Commons\./);
    // No claim the code does not back: no instant face results without the organizer, no bib sign-in.
    assert.doesNotMatch(t, /right away|instantly|sign in with your bib/i);
  });

  it("Terms: the approved terms word for word, as four numbered rows", () => {
    const page = html.terms;
    assert.equal(page.match(/hm-btn--primary/g), null);
    const rows = [...page.matchAll(/<span class="hm-help-term__n" aria-hidden="true">(\d)<\/span><div class="hm-help-term__b"><h2>([^<]+)<\/h2>/g)].map((m) => `${m[1]} ${m[2]}`);
    assert.deepEqual(rows, ["1 Using the gallery", "2 Photos", "3 Availability", "4 Questions"]);
    const t = text(page);
    for (const sentence of [
      "Sign in only with the email address you registered with, using the one-time code we send to it, and never share your code. Do not try to reach other runners' photos or data, or to get around the limits on sign-in attempts.",
      "Gallery previews are watermarked and are for viewing. Photos remain the property of the event organizer or its photographers; download and use rights, where offered, are set out when you get a photo.",
      "A gallery is open while its event is published. The organizer can close it, and photos can be removed at any time.",
      "See the privacy policy or contact us .",
    ]) {
      assert.ok(t.includes(sentence), sentence);
    }
    assert.match(page, /<a class="hm-link" href="\/privacy">privacy policy<\/a> or <a class="hm-link" href="\/contact">contact us<\/a>/);
  });

  // P6-050: the user's request of 23 December 2026 to fix the empty Terms layout, keeping the text.
  it("Terms: compact rows, a last-updated line and the contact band", () => {
    const page = html.terms;
    assert.match(page, /<p class="hm-help-updated">Last updated <time dateTime="2026-12-15">15 December 2026<\/time><\/p>/i);
    assert.match(page, /<section class="hm-help-split hm-help-split--short hm-on-ink" id="contact-us"/);
    assert.match(page, /href="mailto:hello@fotosho\.co"/);
    const css = read("src/app/help.css").replace(/\r\n/g, "\n");
    assert.match(page, /WhatsApp \+92 335 3375048/);
    assert.ok(page.indexOf('class="hm-help-terms"') < page.indexOf("hm-help-split--short"), "the terms come before the contact band");
    const term = css.match(/\.hm-help-term__n \{[^}]*\}/)?.[0] ?? "";
    assert.doesNotMatch(term, /clamp\(/, "the row numbers are no longer set large");
    assert.match(css, /\.hm-help-term__b \{ display: grid; grid-template-columns: minmax\(0, 4fr\) minmax\(0, 8fr\);/);
    const narrow = css.slice(css.indexOf("@media (max-width: 60rem)"));
    assert.match(narrow, /\.hm-help-term__b \{ grid-template-columns: minmax\(0, 1fr\); \}/, "the title stacks over its text on narrow screens");
    assert.match(narrow, /\.hm-help-split--short \.hm-help-split__photo \{ min-height: 260px; \}/);
  });

  // P6-048: the user's choice of 23 December 2026 (canvas 'Contact and support page layouts', layout
  // C with layout D's quick answers), replacing the round 32 board.
  it("Contact: quick answers, the event search, the photo and ink band with the email and WhatsApp, and no message form", () => {
    const page = html.contact;
    const rows = [...page.matchAll(/<details class="hm-pub-pol hm-help-q"( open="")?><summary><h3>([^<]+)<\/h3><\/summary>/g)];
    assert.deepEqual(rows.map((m) => m[2]), ["My photos aren’t there yet", "A photo isn’t me", "No code arrived", "Too many attempts", "Where are my downloads?", "What happens to my selfie?"]);
    assert.deepEqual(rows.map((m) => Boolean(m[1])), [true, false, false, false, false, false], "only the first answer starts open");
    const t = text(page);
    for (const line of [
      "Most answers are on this page. If yours isn’t, write to us.",
      "For anything about one race, ask your event’s organizer, named on the event page.",
      "Never share your sign-in code.",
      "Choose “This isn’t me” on the photo and it leaves your gallery.",
      "Photos appear once the organizer has matched and published them, and more can arrive after the race.",
      "Check your spam folder and that you used the email you registered with, then ask for a new code on the event’s sign-in page. Codes last 10 minutes.",
      "Sign-in pauses after repeated wrong codes. Try again later.",
      "Sign in to your event and open Your orders.",
      "It is deleted within 24 hours. Face data for an event goes when its gallery closes or 90 days after the event, whichever comes first.",
      "Still stuck? Write to us.",
      "Before you write",
      "Never send us your sign-in code.",
    ]) {
      assert.ok(t.includes(line), line);
    }
    assert.match(page, /<a class="hm-link" href="\/privacy">Privacy policy<\/a>/);
    assert.match(page, /<section class="hm-help-split hm-on-ink" id="contact-us"/);
    assert.match(page, /<img src="\/img\/home\/hero\/runners-above\.jpg" width="1600" height="1050" alt=""/);
    assert.match(page, /<a class="hm-pub-talk__mail" href="mailto:hello@fotosho\.co">hello@fotosho\.co<\/a>/);
    assert.match(page, /<a href="https:\/\/wa\.me\/923353375048" target="_blank" rel="noopener noreferrer" class="hm-help-split__wa"><svg[^>]*aria-hidden="true"[^>]*>.*?<\/svg>WhatsApp \+92 335 3375048<span class="visually-hidden"> \(opens in a new tab\)<\/span><\/a>/);
    assert.match(page, /<a class="hm-btn hm-btn--secondary" href="mailto:hello@fotosho\.co">Talk to us<\/a><a class="hm-link" href="\/organizers">How it works for organizers<\/a>/);
    assert.match(page, /<a class="hm-btn hm-btn--secondary" href="\/login">Staff sign in<\/a>/);
    // The one form is the homepage's event search, a GET to /#events; nothing here takes a message.
    assert.equal(page.match(/<form/g)?.length, 1);
    const form = page.match(/<form [^>]*>/)![0];
    for (const attribute of ['class="hm-help-find__form"', 'method="get"', 'action="/#events"', 'role="search"', 'aria-labelledby="find-title"']) assert.ok(form.includes(attribute), attribute);
    const input = page.match(/<input [^>]*>/)![0];
    for (const attribute of ['id="contact-event-search"', 'name="name"', 'type="search"']) assert.ok(input.includes(attribute), attribute);
    assert.equal(page.match(/<input/g)?.length, 1);
    assert.doesNotMatch(page, /<textarea|method="post"|type="email"/i);
    assert.equal(page.match(/hm-btn--primary/g)?.length, 1, "the one lime button is Search");
    // No reply time or opening hours: none has been decided.
    assert.doesNotMatch(t, /\brepl(y|ies)\b|\brespon[ds]|working day|business day|opening hours|\b(mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?\b|\d ?(am|pm)\b|\b\d{1,2}:\d{2}\b|\bPKT\b/i);
  });

  it("Contact: the answers give the same times as the privacy policy", () => {
    const privacy = read("src/app/privacy/page.tsx");
    assert.match(privacy, /Selfies are deleted within 24 hours\./);
    assert.match(privacy, /when its gallery closes or 90 days after the event/);
    assert.match(privacy, /Sign-in codes expire after 10 minutes/);
    const contact = read("src/app/contact/page.tsx");
    assert.match(contact, /deleted within 24 hours/);
    assert.match(contact, /when its gallery closes or 90 days after the event, whichever comes first/);
    assert.match(privacy, /whichever comes first/);
    // A code is sent only to an email on the roster (the event page says so), so the answer names it.
    assert.match(contact, /the email you registered with/);
    assert.match(contact, /Codes last 10 minutes/);
    // The gallery's own words for hiding a photo and for the page that holds the downloads.
    assert.match(read("src/app/events/[eventId]/me/GalleryShopView.tsx"), /This isn't me/);
    assert.match(read("src/app/events/[eventId]/page.tsx"), /href="\/participant\/orders">Your orders</);
  });

  it("Contact: the search is a full-width tinted band directly above the contact band (P6-049)", () => {
    const page = html.contact;
    assert.match(page, /<\/section><section class="hm-help-findband" aria-labelledby="find-title"><div class="hm-container"><div class="hm-help-find"><h2 id="find-title">Looking for your photos\?<\/h2><form /);
    assert.match(page, /<\/form><\/div><\/div><\/section><section class="hm-help-split hm-on-ink" id="contact-us"/);
    const css = read("src/app/help.css").replace(/\r\n/g, "\n");
    assert.match(css, /\.hm-help-findband \{ background: var\(--color-paper-2\); \}/);
    const find = css.match(/\.hm-help-find \{[^}]*\}/)![0];
    assert.doesNotMatch(find, /margin|border|background/, "the band carries the tint; the box has no gap, rule or card of its own");
    assert.match(css, /\.hm-help-qa \{ padding-block: var\(--space-2xl\); \}/);
  });

  it("Contact: the two-column parts stack on tablets and phones", () => {
    const css = read("src/app/help.css").replace(/\r\n/g, "\n");
    const narrow = css.slice(css.indexOf("@media (max-width: 60rem)"));
    assert.match(narrow, /\.hm-help-qa__in, \.hm-help-find, \.hm-help-split, \.hm-help-roles \{ grid-template-columns: minmax\(0, 1fr\); \}/);
    assert.match(narrow, /\.hm-help-split__b \{ max-width: none;/);
  });

  it("style only through hm- classes and tokens, with no animation", () => {
    const css = read("src/app/help.css");
    for (const selector of selectors(css)) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    const rules = css.replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(rules, /transition|animation|@keyframes/);
    assert.doesNotMatch(rules, /#[0-9a-f]{3,8}\b|rgb\(|hsl\(|oklch\(/i);
    for (const file of Object.values(PAGES)) {
      const source = read(file);
      assert.match(source, /import "\.\.\/public\.css";\nimport "\.\.\/help\.css";/, file);
    }
  });
});
