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
      assert.doesNotMatch(page, /Sample|example\.com|<form/, name);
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
    assert.match(page, /Photograph, cropped and tinted: <a href="https:\/\/commons\.wikimedia\.org\/wiki\/File:David_Bizet_-_Marathon_de_Paris_2014\.jpg">Marie-Lan Nguyen<\/a> \(<a href="https:\/\/creativecommons\.org\/licenses\/by\/3\.0\/">CC BY 3\.0<\/a>\), via Wikimedia Commons\./);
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

  it("Contact: runners first with the fixes, then the ink band with the email and WhatsApp, and no form", () => {
    const page = html.contact;
    assert.equal(page.match(/hm-btn--primary/g), null);
    const fixes = [...page.matchAll(/<div><dt>([^<]+)<\/dt><dd>([^<]+)<\/dd><\/div>/g)].map((m) => m[1]);
    assert.deepEqual(fixes, ["No code arrived", "Too many attempts"]);
    const t = text(page);
    for (const line of [
      "Runners, start with your event’s organizer. Everyone else, write to us.",
      "For a missing or wrong photo, a sign-in problem or a question about your data, ask your event’s organizer, named on the event page.",
      "Include the event name and your bib. Never share your code.",
      "Check your spam folder, then ask for a new code on the event’s sign-in page.",
      "Sign-in pauses after repeated wrong codes. Try again later.",
      "Questions, partnerships, or running your event with us.",
      "Never send us your sign-in code.",
    ]) {
      assert.ok(t.includes(line), line);
    }
    assert.match(page, /<section class="hm-pub-talk hm-on-ink" id="contact-us"/);
    assert.match(page, /<a class="hm-pub-talk__mail" href="mailto:hello@fotosho\.co">hello@fotosho\.co<\/a>/);
    assert.match(page, /target="_blank" rel="noopener noreferrer" class="hm-link">WhatsApp \+92 335 3375048<span class="visually-hidden"> \(opens in a new tab\)<\/span><\/a>/);
    assert.match(page, /<a class="hm-link" href="\/organizers">how it works for organizers<\/a>/);
    assert.doesNotMatch(page, /<form|<input|<textarea/);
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
