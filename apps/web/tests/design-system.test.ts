import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { formatDate } from "../src/components/format.ts";

// P6-015: the shared design system (tokens, fonts, the logo, the public header and footer) and
// the homepage, from the owner's approved page 3 boards in docs/design/approved/.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const ROOT = join(WEB, "..", "..");
const read = (path: string) => readFileSync(join(WEB, path), "utf8");

/** The declarations of the first top-level rule whose selector is exactly `selector`. */
function declarations(css: string, selector: string): Record<string, string> {
  const start = css.search(new RegExp(`(^|\\n)${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{`));
  assert.ok(start >= 0, `${selector} rule exists`);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
  return Object.fromEntries(body.split(";").map((d) => d.split(/:(.*)/s).map((x) => x.trim())).filter((d) => d[0]).map((d) => [d[0]!, d[1] ?? ""]));
}

/** Every selector of every rule, media blocks included, comments removed. */
function selectors(css: string): string[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  // Split selector lists on top-level commas only (not inside :is() or :where()).
  const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
  return [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
}

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : /\.(tsx?|css)$/.test(path) ? [path] : [];
  });
}

describe("design system (P6-015)", () => {
  it("carries every token of the approved tokens.css with the same value", () => {
    const approved = declarations(readFileSync(join(ROOT, "docs/design/approved/tokens.css"), "utf8"), ":root");
    const system = declarations(read("src/app/system.css"), ":root");
    assert.ok(Object.keys(approved).length > 60, "the approved tokens were read");
    for (const [name, value] of Object.entries(approved)) {
      if (name.startsWith("--font-") || name === "color-scheme") continue; // fonts point at the self-hosted files
      assert.equal(system[name], value, name);
    }
    // No later :root rule outside the gutter media queries overrides them.
    assert.equal(selectors(read("src/app/system.css")).filter((s) => s === ":root").length, 3);
  });

  it("restyles pages without a board only through the body face, the logo, the skip link and hm- classes", () => {
    const allowed = /^(:root|body|:where\(\.hm\)|\.hm\b|\.hm-|\.brand|\.topbar \.brand|\.sidebar-brand \.brand|\.skip-link)/;
    for (const css of ["src/app/system.css", "src/app/home.css", "src/app/login/login.css", "src/app/dashboard/o/[orgId]/(org)/events.css", "src/app/events/[eventId]/event.css", "src/app/dashboard/o/[orgId]/events/[eventId]/overview.css", "src/app/dashboard/admin/admin.css", "src/app/errors.css"]) {
      for (const selector of selectors(read(css))) assert.match(selector, allowed, `${css}: ${selector}`);
    }
    // base.css's element rules stay inside .hm and weigh no more than the old element rules.
    for (const selector of selectors(read("src/app/system.css"))) {
      if (/^\.hm [a-z]|^\.hm (h1|h2|h3|p|a|img|svg)\b/.test(selector)) assert.fail(`unscoped weight: ${selector}`);
    }
  });

  it("keeps the skip link above the public header", () => {
    const system = read("src/app/system.css");
    const root = declarations(system, ":root");
    assert.equal(declarations(system, ".skip-link")["z-index"], "var(--z-toast)");
    assert.equal(declarations(system, ".hm-nav")["z-index"], "var(--z-sticky-nav)");
    assert.ok(Number(root["--z-toast"]) > Number(root["--z-sticky-nav"]));
  });

  it("formats an event's day in its own timezone", () => {
    assert.equal(formatDate("2026-12-12T20:00:00Z", "Asia/Karachi"), "13 Dec 2026");
    assert.equal(formatDate("2026-12-12T20:00:00Z", "UTC"), "12 Dec 2026");
    assert.equal(formatDate(null, "UTC"), "Not scheduled");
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

  it("keeps the public header's links and puts one Staff sign in at its end", () => {
    const chrome = read("src/components/PublicChrome.tsx");
    const header = chrome.slice(chrome.indexOf("export function PublicHeader"), chrome.indexOf("export function PublicFooter"));
    for (const href of ["/#events", "/organizers", "/about", "/privacy"]) assert.match(header, new RegExp(`href="${href}"`), href);
    // P6-018: shown by default; only a runner signed in to their gallery gets the header without it.
    assert.match(header, /export function PublicHeader\(\{ onPhoto = false, staffSignIn = true, current \}/);
    // P6-047: the phone menu follows it, hidden above 40rem.
    assert.match(header, /\{staffSignIn \? <Link className="hm-btn hm-btn--on-ink hm-btn--small" href="\/login">Staff sign in<\/Link> : null\}\s*<PhoneMenu staffSignIn=\{staffSignIn\} current=\{current\} \/>\s*<\/nav>/);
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
    assert.match(page, /\{page\?\.nextCursor \? \(\s*<div className="hm-more">\s*<Link className="hm-btn hm-btn--secondary" href=\{`\$\{directoryHref\(search, page\.nextCursor\)\}#events`\}>More events<\/Link>/);
    assert.match(page, /\{filtered \? \(\s*<p className="hm-results">[\s\S]*?<Link className="hm-link" href="\/#events">Clear filters<\/Link>/);
    assert.match(page, /\{failed \? \(\s*<div className="hm-state" role="status">[\s\S]*?href=\{directoryHref\(search\)\}>Try again<\/Link>/);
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
    for (const sample of ["PKR", "13 Dec 2026"]) assert.ok(!page.includes(sample), sample);
    const samples = /City Half Marathon|Riverside Marathon|Downtown 10K|Bridge Run|Hill Climb Trail|Old Town Half|Night Run 5K|Lakeside Marathon|you@example\.com/;
    for (const path of sources(join(WEB, "src"))) assert.doesNotMatch(readFileSync(path, "utf8"), samples, path);
  });

  it("credits every photograph it shows, and never the unlicensed stock preview", () => {
    const authors: Record<string, string> = {
      "hero-stride.jpg": "Petar Milošević",
      "pick-3.jpg": "Petar Milošević",
      "pick-1.jpg": "gadl",
      "pick-2.jpg": "DanHuddleston",
    };
    // The hero's photos are listed in lib/hero-slides.ts (P6-043). Its hero/ photos are from Unsplash,
    // whose licence needs no credit; hero-slides.ts names each photographer and photo.
    // The showcase photo (P6-045, lib/showcase.ts, in showcase/) is from Pexels, whose licence needs no
    // credit either. bib-read.jpg left the homepage with it; the photo discovery page still credits it.
    const slides = read("src/lib/hero-slides.ts");
    const shown = [...page.matchAll(/src="\/img\/home\/([a-z0-9-]+\.jpg)"/g), ...slides.matchAll(/src: "\/img\/home\/([a-z0-9-]+\.jpg)"/g)].map((m) => m[1]!);
    assert.deepEqual([...new Set(shown)].sort(), Object.keys(authors).sort());
    const credits = page.slice(page.indexOf("function PhotoCredits"));
    for (const [file, author] of Object.entries(authors)) {
      assert.ok(existsSync(join(WEB, "public/img/home", file)), file);
      assert.ok(credits.includes(`>${author}</a>`), `${file} is credited to ${author}`);
    }
    const licences: Record<string, [string, string]> = {
      "Petar Milošević": ["by-sa/4.0", "CC BY-SA 4.0"],
      gadl: ["by-sa/2.0", "CC BY-SA 2.0"],
      DanHuddleston: ["by-sa/4.0", "CC BY-SA 4.0"],
    };
    for (const [author, [path, name]] of Object.entries(licences)) {
      const after = credits.slice(credits.indexOf(`>${author}</a>`));
      assert.match(after, new RegExp(`^>${author}</a>\\{" "\\}\\s*\\(<a href="https://creativecommons\\.org/licenses/${path}/">${name}</a>\\)`), author);
    }
    assert.match(credits, /cropped, the hero also tinted/);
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

/** The number of colour components in a baseline or progressive JPEG's frame header (1 = grey). */
function jpegComponents(bytes: Buffer): number {
  for (let i = 2; i < bytes.length - 9; ) {
    assert.equal(bytes[i], 0xff, "JPEG marker");
    const marker = bytes[i + 1]!;
    if (marker === 0xc0 || marker === 0xc2) return bytes[i + 9]!;
    i += 2 + bytes.readUInt16BE(i + 2);
  }
  throw new Error("no frame header");
}

describe("photos in full colour (P6-042, owner decision 21 Dec 2026)", () => {
  it("shows photos in colour; only the homepage hero and its photo in the organizer panel keep the grayscale ink duotone", () => {
    const system = read("src/app/system.css");
    assert.deepEqual(declarations(system, ".hm-photo > img").filter, undefined);
    assert.deepEqual(declarations(system, ".hm-photo > img")["mix-blend-mode"], undefined);
    assert.equal(declarations(system, ".hm-photo--duotone > img").filter, "grayscale(1) contrast(1.2)");
    assert.ok(selectors(system).includes(".hm-photo--duotone::before"));
    assert.ok(!selectors(system).includes(".hm-photo::before"), "no ink layer on every photo");
    for (const file of sources(join(WEB, "src"))) {
      const text = readFileSync(file, "utf8");
      // The duotone rule itself, and the hero's own grayscale under it.
      if (file.endsWith("home.css") || file.endsWith("system.css")) continue;
      assert.doesNotMatch(text, /grayscale\(\s*(1|100%)\s*\)|saturate\(\s*0(%|\.0+)?\s*\)/, file);
      if (file.endsWith(".tsx")) assert.ok(!text.includes("hm-photo--duotone") || file.endsWith(join("components", "HeroSlideshow.tsx")), file);
    }
    assert.match(read("src/components/HeroSlideshow.tsx"), /<figure ref=\{figure\} className="hm-hero__photo hm-photo hm-photo--duotone">/);
    assert.match(read("src/app/page.tsx"), /<HeroSlideshow slides=\{HERO_SLIDES\} \/>/);
    // In home.css only the hero's slide images and the same photo in the organizer panel (P6-044,
    // request of 22 December 2026) may be grayed.
    const home = read("src/app/home.css").replace(/\/\*[\s\S]*?\*\//g, "");
    const grays = [...home.matchAll(/([^{}]+)\{[^{}]*grayscale\([^{}]*\}/g)].map((m) => m[1]!.trim());
    assert.deepEqual(grays, [".hm-slide > img", ".hm-course__shot > img"]);
  });

  it("ships the sample photographs as colour files", () => {
    for (const file of ["home/bib-read.jpg", "home/pick-1.jpg", "home/pick-2.jpg", "home/pick-3.jpg", "auth/start-line.jpg", "auth/start-line-800.jpg", "public/riverside.jpg"]) {
      assert.equal(jpegComponents(readFileSync(join(WEB, "public/img", file))), 3, file);
    }
  });
});
