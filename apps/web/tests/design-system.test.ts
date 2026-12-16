import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-015: the shared design system (tokens, fonts, the logo, the public header and footer) and
// the homepage, from the owner's approved page 3 boards in docs/design/approved/.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const ROOT = join(WEB, "..", "..");
const read = (path: string) => readFileSync(join(WEB, path), "utf8");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : /\.(tsx?|css)$/.test(path) ? [path] : [];
  });
}

describe("design system (P6-015)", () => {
  it("carries every token of the approved tokens.css with the same value", () => {
    const approved = readFileSync(join(ROOT, "docs/design/approved/tokens.css"), "utf8");
    const system = read("src/app/system.css");
    const tokens = [...approved.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)];
    assert.ok(tokens.length > 60, "the approved tokens were read");
    for (const [, name, value] of tokens) {
      if (name!.startsWith("--font-")) continue; // the app points these at its self-hosted fonts
      assert.ok(system.includes(`${name}: ${value!.trim()};`), `${name} keeps the approved value ${value}`);
    }
  });

  it("serves its three typefaces from this site, with their licences, and asks Google for nothing", () => {
    const fonts = read("src/app/fonts/fonts.ts");
    assert.match(fonts, /from "next\/font\/local"/);
    for (const file of ["albert-sans-latin.woff2", "saira-condensed-800-latin.woff2", "urbanist-italic-latin.woff2", "OFL-AlbertSans.txt", "OFL-SairaCondensed.txt", "OFL-Urbanist.txt"]) {
      assert.ok(existsSync(join(WEB, "src/app/fonts", file)), file);
    }
    assert.match(read("src/app/layout.tsx"), /<html lang="en" className=\{fontVariables\}>/);
    for (const path of sources(join(WEB, "src"))) {
      assert.doesNotMatch(readFileSync(path, "utf8"), /fonts\.(googleapis|gstatic)\.com|next\/font\/google/, path);
    }
  });

  it("draws the Stride lockup: the lens ring, two brackets and the wordmark with its full stop", () => {
    const brand = read("src/components/Brand.tsx");
    assert.match(brand, /aria-label="Fotosho home"/);
    assert.match(brand, /d="M49\.65 30A20 20 0 0 0 41\.55 68\.13M50\.35 70A20 20 0 0 0 58\.45 31\.87"/);
    assert.match(brand, /className="stroke-accent" d="M92 64v14q0 14-14 14H64"/);
    assert.match(brand, /<span className="brand-word">fotosho<span className="brand-dot">\.<\/span><\/span>/);
    // The old double-slash mark is gone from the logo and the icons.
    for (const path of ["src/components/Brand.tsx", "src/app/icon.svg"]) {
      assert.doesNotMatch(read(path), /m5 21 7-14h5l-7 14H5Z/, path);
    }
  });

  it("keeps the public header's links and puts one Sign in at its end", () => {
    const chrome = read("src/components/PublicChrome.tsx");
    const header = chrome.slice(chrome.indexOf("export function PublicHeader"), chrome.indexOf("export function PublicFooter"));
    for (const href of ["/#events", "/organizers", "/about", "/privacy"]) assert.match(header, new RegExp(`href="${href}"`), href);
    assert.match(header, /<Link className="hm-btn hm-btn--on-ink hm-btn--small" href="\/login">Sign in<\/Link>\s*<\/nav>/);
  });
});

describe("homepage (P6-015)", () => {
  const page = read("src/app/page.tsx");

  it("still lists the published events from the API with every state of the live page", () => {
    assert.match(page, /publicClient\(\)\.get<Page<PublicEvent>>\("\/v1\/events", directoryQuery\(search\)\)/);
    assert.match(page, /export const dynamic = "force-dynamic"/);
    for (const text of [
      "A quick pause at the start line.",
      "We couldn’t load the events right now. Please try again in a moment.",
      "No finish lines found. Yet.",
      "The next story is on its way.",
      "Events will appear here when organizers publish them. Check back soon.",
      "See all events",
      "Clear filters",
      "More events",
    ]) {
      assert.ok(page.includes(text), text);
    }
    assert.match(page, /href=\{`\$\{directoryHref\(search, page\.nextCursor\)\}#events`\}/);
    assert.match(page, /href=\{`\/events\/\$\{event\.id\}`\}/);
  });

  it("searches events by name only (owner decision, 16 December 2026)", () => {
    const form = page.slice(page.indexOf("<form"), page.indexOf("</form>"));
    assert.match(form, /action="\/#events"/);
    assert.match(form, /name="name"[^>]*maxLength=\{100\}/);
    assert.doesNotMatch(form, /name="(from|before)"|type="date"/);
    assert.doesNotMatch(page, /by name or date/);
  });

  it("ships none of the board's sample content", () => {
    for (const sample of ["City Half Marathon", "Riverside Marathon", "Downtown 10K", "Bridge Run", "Lakeside Marathon", "you@example.com", "13 Dec 2026", "PKR"]) {
      assert.ok(!page.includes(sample), sample);
    }
  });

  it("credits every photograph it shows, and never the unlicensed stock preview", () => {
    const authors: Record<string, string> = {
      "hero-stride.jpg": "Petar Milošević",
      "pick-3.jpg": "Petar Milošević",
      "bib-read.jpg": "Marie-Lan Nguyen",
      "pick-1.jpg": "gadl",
      "pick-2.jpg": "DanHuddleston",
    };
    const shown = [...page.matchAll(/src="\/img\/home\/([a-z0-9-]+\.jpg)"/g)].map((m) => m[1]!);
    assert.deepEqual([...new Set(shown)].sort(), Object.keys(authors).sort());
    const credits = page.slice(page.indexOf("function PhotoCredits"));
    for (const [file, author] of Object.entries(authors)) {
      assert.ok(existsSync(join(WEB, "public/img/home", file)), file);
      assert.ok(credits.includes(`>${author}</a>`), `${file} is credited to ${author}`);
    }
    assert.match(page, /<PublicFooter credits=\{<PhotoCredits \/>\} \/>/);
    // The board's hero was a 612 px stock preview without a licence; it must not come back.
    const hero = readFileSync(join(WEB, "public/img/home/hero-stride.jpg"));
    assert.ok(hero.length > 100_000, "the hero is the 1600 px Commons photo, not the 31 KB stock preview");
  });

  it("gives the skip link its target and keeps the photo nav", () => {
    assert.match(page, /<PublicHeader onPhoto \/>/);
    assert.match(page, /<main className="hm-home__main" id="main-content">/);
  });
});
