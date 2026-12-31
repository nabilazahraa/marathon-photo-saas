import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-035: the public Organizers, About and Privacy pages from the owner's locked round 31 boards
// (docs/design/approved/pages/organizers.html, about.html, privacy.html; page-3 copies
// PublicOrganizers-yqp5, PublicAbout-s57w, PublicPrivacy-aa3k).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const PAGES = { organizers: "src/app/organizers/page.tsx", about: "src/app/about/page.tsx", privacy: "src/app/privacy/page.tsx" } as const;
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
const text = (markup: string) => markup.replace(/<[^>]+>/g, " ").replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");

/** Every selector of every rule, media blocks included, comments removed. */
function selectors(css: string): string[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
  return [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
}

describe("public pages, round 31 (P6-035)", () => {
  it("sit in the design system with the ink header, the current page marked, and the compact footer", () => {
    for (const name of Object.keys(PAGES) as PageName[]) {
      const page = html[name];
      assert.match(page, /<div class="hm hm-pub"><a class="skip-link" href="#main-content">/, name);
      assert.match(page, /<main class="hm-pub-main" id="main-content">/, name);
      assert.match(page, /<header class="hm-nav">/, name);
      assert.match(page, /<footer class="hm-mast">/, name);
      // Exactly one header link is marked, and it is this page. The phone menu (P6-047, hidden above
      // 40rem) repeats the links, and marks the same page in its own list.
      const menuAt = page.indexOf('<details class="hm-menu">');
      const menuEnd = page.indexOf("</details>", menuAt);
      assert.ok(menuAt > 0 && menuEnd > menuAt, name);
      const bar = page.slice(0, menuAt) + page.slice(menuEnd);
      assert.deepEqual([...bar.matchAll(/<a href="([^"]+)" aria-current="page">/g)].map((m) => m[1]), [`/${name}`], name);
      assert.deepEqual([...page.slice(menuAt, menuEnd).matchAll(/<a href="([^"]+)" aria-current="page">/g)].map((m) => m[1]), [`/${name}`], name);
    }
    // The existing URLs stay: the header still links all three, and the footer every public page.
    const chrome = read("src/components/PublicChrome.tsx");
    for (const href of ["/organizers", "/about", "/privacy"]) assert.match(chrome, new RegExp(`<Link href="${href}" aria-current=\\{here\\("${href.slice(1)}"\\)\\}>`), href);
  });

  it("show one lime button a screen and no New tags or board samples", () => {
    assert.equal(html.organizers.match(/hm-btn--primary/g)?.length, 1);
    assert.equal(html.about.match(/hm-btn--primary/g)?.length, 1);
    assert.equal(html.privacy.match(/hm-btn--primary/g), null);
    for (const name of Object.keys(PAGES) as PageName[]) {
      assert.doesNotMatch(html[name], /tag-new|>New</, name);
      assert.doesNotMatch(html[name], /6331|Sample|example\.com/, name);
    }
  });

  it("Organizers: the hero actions, the course to the finish, the fee and the contact band", () => {
    const page = html.organizers;
    assert.match(page, /<a class="hm-btn hm-btn--primary" href="mailto:hello@fotosho\.co">Talk to us<\/a>/);
    assert.match(page, /<a class="hm-btn hm-btn--on-ink" href="\/photo-discovery">How photos are found<\/a>/);
    const course = [...page.matchAll(/<li class="hm-pub-course__s[^"]*">.*?<h3>([^<]+)<\/h3>/g)].map((m) => m[1]);
    assert.deepEqual(course, ["Set up your event", "Invite your photographers", "Fotosho finds each runner", "Publish", "Every runner has their photos"]);
    assert.match(page, /<span class="hm-pub-course__flag" aria-hidden="true"><\/span><h3>Every runner has their photos<\/h3>/);
    // The fee as the owner decided it; the page does not mention the undecided Free and Prepaid fees.
    assert.match(page, /<p class="hm-pub-fee__big">20%<\/p>/);
    for (const line of ["One fee, only when you sell", "Taken from what the runner paid, after any coupon.", "A refund returns its fee.", "No charge per upload, photo or runner."]) {
      assert.ok(page.includes(line), line);
    }
    assert.equal(text(page).match(/20%/g)?.length, 1, "20% appears only in the fee section");
    assert.match(page, /<a class="hm-link" href="\/privacy">Read the privacy policy<\/a>/);
    assert.match(page, /target="_blank" rel="noopener noreferrer">WhatsApp \+92 335 3375048<span class="visually-hidden"> \(opens in a new tab\)<\/span><\/a>/);
    // Review round 1: the fee is the new pricing; events on an earlier photo plan keep it (the API still bills those plans).
    assert.match(page, /<p class="hm-pub-fee__note">This is our new pricing\. An event already on an earlier photo plan keeps that plan\.<\/p>/);
    // P6-052: the privacy statements sit over a darkened race photo.
    assert.match(page, /<section class="hm-pub-band hm-pub-band--photo hm-on-ink" id="privacy" aria-labelledby="privacy-title"><img class="hm-pub-band__photo" src="\/img\/home\/hero\/runners-above\.jpg"[^>]* alt=""/);
  });

  it("About: the roles, the mission line, the values with the 20%, and the link to the photo credits", () => {
    const page = html.about;
    assert.match(page, /<a class="hm-btn hm-btn--primary" href="\/#events">Find your event<\/a>/);
    assert.match(page, /<a class="hm-btn hm-btn--secondary" href="\/organizers">For organizers<\/a>/);
    assert.deepEqual([...page.matchAll(/<ul class="hm-pub-roles"[^>]*>(.*?)<\/ul>/g)].flatMap((m) => [...m[1]!.matchAll(/<h3>([^<]+)<\/h3>/g)].map((h) => h[1])), ["Runners", "Organizers", "Photographers"]);
    assert.ok(page.includes("Months of training, one unforgettable morning."));
    assert.ok(page.includes("We keep 20% of each sale and pay out the rest. Events on an earlier photo plan keep that plan."));
    assert.equal(text(page).match(/20%/g)?.length, 1, "20% appears only under Fair to organizers");
    assert.match(page, /<img src="\/img\/public\/riverside\.jpg"/);
    assert.match(page, /<a class="hm-link hm-pub-why__credits" href="\/photo-credits">Photo credits<\/a>/);
    assert.ok(page.includes("please ask your event’s organizer first"));
  });

  it("About: both founders, each with a portrait, role, email and LinkedIn (P6-053)", () => {
    const who = html.about.match(/<section class="hm-pub-band" id="who".*?<\/section>/)?.[0] ?? "";
    const people = [...who.matchAll(/<li>(.*?)<\/li>/g)].map((m) => m[1]!);
    assert.equal(people.length, 2);
    const facts = [["Nabila Zahra", "nabila", "nabilazahra17"], ["Shaheer Tariq", "shaheer", "shaheertariq01"]] as const;
    facts.forEach(([name, key, profile], i) => {
      const person = people[i]!;
      assert.match(person, new RegExp(`<img src="/img/team/${key}\\.jpg"[^>]* alt="Portrait of ${name}"`), name);
      assert.ok(existsSync(join(WEB, "public/img/team", `${key}.jpg`)), name);
      assert.ok(person.includes(`<h3>${name}</h3><p>Co-founder</p>`), name);
      assert.ok(person.includes(`href="mailto:${key}@fotosho.co">${key}@fotosho.co</a>`), name);
      assert.ok(person.includes(`href="https://www.linkedin.com/in/${profile}/" target="_blank" rel="noopener noreferrer"><svg`), name);
      assert.ok(person.includes(`LinkedIn<span class="visually-hidden">: ${name} (opens in a new tab)</span>`), name);
    });
  });

  it("Privacy: the four retention times, then the live policy word for word in five closed rows", () => {
    const page = html.privacy;
    assert.deepEqual([...page.matchAll(/<span class="hm-pub-keep__n">([^<]+)<\/span>/g)].map((m) => m[1]), ["24 hours", "90 days", "10 minutes", "2 hours"]);
    const rows = [...page.matchAll(/<details class="hm-pub-pol" id="([a-z]+)"><summary><h3>([^<]+)<\/h3><\/summary>/g)].map((m) => [m[1], m[2]]);
    assert.deepEqual(rows, [["who", "Who handles your data"], ["what", "What we use"], ["keep", "How long we keep it"], ["see", "Who can see your photos"], ["choices", "Your choices"]]);
    assert.doesNotMatch(page, /<details[^>]* open/, "every row starts closed");
    // The policy the owner approved on 8 December 2026, with the one line P6-065 adds.
    const policy = text(page);
    for (const sentence of [
      "Fotosho runs race photo galleries for event organizers. The organizer of your event decides which runners and photos are in its gallery; we process that data on the organizer's behalf.",
      "Your registration from the organizer: bib number and registered email address.",
      "Event photos taken by the organizer's photographers, and the bib numbers read from them.",
      "Sign-in records: one-time codes (stored only in a protected, non-reversible form) and session records.",
      "If you choose selfie search and the organizer has enabled it: your selfie and face data, used only to find your photos at that event.",
      "Daily totals of website visits, event pages, sign-ins and galleries. They hold nothing about you.",
      "Selfies are deleted within 24 hours.",
      "Face data for an event is deleted when its gallery closes or 90 days after the event, whichever comes first.",
      "Sign-in codes expire after 10 minutes and sessions after 2 hours.",
      "Only you, signed in with a one-time code sent to your registered email, see your personal gallery. A bib number on its own never gives access. Galleries show watermarked previews; original photos are never shown in the gallery.",
      "To ask about your data or a photo of you, contact us or the organizer of your event.",
    ]) {
      assert.ok(policy.includes(sentence), sentence);
    }
    assert.match(page, /<a class="hm-link" href="\/contact">contact us<\/a>/);
    assert.match(page, /<aside class="hm-pub-ask" aria-labelledby="ask-title"><h2 id="ask-title">Questions about your data\?<\/h2>/);
  });

  it("style only through hm- classes and tokens, with no animation", () => {
    const css = read("src/app/public.css");
    for (const selector of selectors(css)) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    const rules = css.replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(rules, /transition|animation|@keyframes/);
    // Colours come from the tokens.
    assert.doesNotMatch(rules, /#[0-9a-f]{3,8}\b|rgb\(|hsl\(|oklch\(/i);
    for (const file of Object.values(PAGES)) assert.match(read(file), /import "\.\.\/public\.css";/, file);
    // Review round 1: printing opens the closed policy rows.
    const print = rules.slice(rules.indexOf("@media print {"));
    assert.ok(rules.includes("@media print {"), "a print rule");
    assert.match(print, /\.hm-pub-pol::details-content \{ display: block; content-visibility: visible; \}/);
    assert.match(print, /\.hm-pub-pol > :not\(summary\) \{ display: flex; \}/);
  });
});
