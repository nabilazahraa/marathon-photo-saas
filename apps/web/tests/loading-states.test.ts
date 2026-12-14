import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-013: dashboard loading states. A loading.tsx boundary shows a skeleton the moment a link is
// clicked; links that keep the page on screen while they load (tabs, filters, pagers) show a
// spinner; links that would make the website server render a whole layout in the background do
// not prefetch.

const web = fileURLToPath(new URL("..", import.meta.url));
const dashboard = join(web, "src", "app", "dashboard");
const read = (path: string): string => readFileSync(join(web, path), "utf8").replace(/\r\n/g, "\n");

/** Each loading.tsx, by folder under src/app/dashboard, and the skeleton that fits its layout. */
const BOUNDARIES: Record<string, string> = {
  admin: "AdminPageSkeleton",
  "o/[orgId]": "ShellSkeleton",
  "o/[orgId]/(org)": "OrgPageSkeleton",
  "o/[orgId]/events/[eventId]": "EventPageSkeleton",
  "o/[orgId]/events/[eventId]/review": "EventPageSkeleton",
  "o/[orgId]/events/[eventId]/sales": "EventPageSkeleton",
};

function subfolders(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).filter((entry) => entry.isDirectory()).map((entry) => join(dir, entry.name));
}

function hasPageBelow(dir: string): boolean {
  return subfolders(dir).some((sub) => existsSync(join(sub, "page.tsx")) || hasPageBelow(sub));
}

function folders(dir: string): string[] {
  return [dir, ...subfolders(dir).flatMap(folders)];
}

function pageFiles(dir: string): string[] {
  return folders(dir).map((folder) => join(folder, "page.tsx")).filter((file) => existsSync(file));
}

/** Every <Link ...>...</Link> in a source, as its attributes and its children. */
function links(source: string): { attributes: string; children: string }[] {
  return [...source.matchAll(/<Link\b([^>]*)>([\s\S]*?)<\/Link>/g)].map((match) => ({
    attributes: match[1] ?? "",
    children: match[2] ?? "",
  }));
}

function renderSkeletons(): Record<string, string> {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import * as skeletons from "./src/components/Skeletons.tsx";
    const html = {};
    for (const name of ["EventPageSkeleton", "OrgPageSkeleton", "ShellSkeleton", "AdminPageSkeleton"]) {
      html[name] = renderToStaticMarkup(createElement(skeletons[name]));
    }
    process.stdout.write(JSON.stringify(html));
  `], { cwd: web, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout) as Record<string, string>;
}

describe("dashboard loading boundaries", () => {
  it("each boundary shows the skeleton that fits the layout around it", () => {
    for (const [folder, skeleton] of Object.entries(BOUNDARIES)) {
      const source = read(join("src/app/dashboard", folder, "loading.tsx"));
      assert.match(source, new RegExp(`import \\{ ${skeleton} \\} from "(\\.\\./)+components/Skeletons\\.tsx";`), folder);
      assert.match(source, new RegExp(`export default function Loading\\(\\) \\{\\s*return <${skeleton} />;\\s*\\}`), folder);
    }
  });

  it("stays below the render-time redirects of the dashboard root and the organization check", () => {
    // dashboard/page.tsx redirects while rendering and o/[orgId]/layout.tsx refuses non-members.
    // A boundary above either would stream the page first and turn a 307 or 404 into a 200.
    assert.equal(existsSync(join(dashboard, "loading.tsx")), false);
    assert.equal(existsSync(join(dashboard, "o", "loading.tsx")), false);
    assert.match(read("src/app/dashboard/page.tsx"), /redirect\(/);
    assert.match(read("src/app/dashboard/o/[orgId]/layout.tsx"), /await requireOrg\(/);
  });

  it("gives every page that links to pages below it a boundary of its own", () => {
    // Next.js shows the loading.tsx of the folder where the old and new routes part, so a
    // section with sub-pages (a runner, an order) needs one beside its own page.
    for (const root of [join(dashboard, "o", "[orgId]"), join(dashboard, "admin")]) {
      for (const folder of folders(root)) {
        if (existsSync(join(folder, "page.tsx")) && hasPageBelow(folder)) {
          assert.ok(existsSync(join(folder, "loading.tsx")), `${folder} has pages below it but no loading.tsx`);
        }
      }
    }
  });

  it("draws the sidebar and <main> only where the layout does not", () => {
    // The layouts that stay on screen already draw the sidebar and <main>; a skeleton that drew
    // them again would nest a second <main id="main-content"> on the page.
    assert.match(read("src/app/dashboard/o/[orgId]/(org)/layout.tsx"), /<main id="main-content"/);
    assert.match(read("src/app/dashboard/o/[orgId]/events/[eventId]/layout.tsx"), /<main id="main-content"/);
    assert.doesNotMatch(read("src/app/dashboard/o/[orgId]/layout.tsx"), /<main\s|<Sidebar/);
    assert.doesNotMatch(read("src/app/dashboard/admin/layout.tsx"), /<main\s/);

    const html = renderSkeletons();
    const mains = (markup: string) => markup.match(/<main\b/g)?.length ?? 0;
    assert.equal(mains(html.EventPageSkeleton!), 0);
    assert.equal(mains(html.OrgPageSkeleton!), 0);
    assert.equal(mains(html.ShellSkeleton!), 1);
    assert.match(html.ShellSkeleton!, /^<aside class="sidebar skel-sidebar" aria-hidden="true">/);
    assert.match(html.ShellSkeleton!, /<main id="main-content" class="app-main">/);
    assert.equal(mains(html.AdminPageSkeleton!), 1);
    assert.match(html.AdminPageSkeleton!, /^<main id="main-content">/);
  });

  it("announces loading once and hides the placeholder shapes from assistive technology", () => {
    for (const [name, markup] of Object.entries(renderSkeletons())) {
      assert.equal(markup.match(/role="status"/g)?.length, 1, name);
      assert.match(markup, /<div class="skel-region" role="status"><span class="visually-hidden">Loading page<\/span><div aria-hidden="true">/, name);
      // aria-busy would silence the announcement; the skeleton is a placeholder, not content.
      assert.doesNotMatch(markup, /aria-busy/, name);
      assert.doesNotMatch(markup, /<(a|button|form|input|img)\b/, name);
      assert.equal(markup.replace(/<[^>]+>/g, "").trim(), "Loading page", `${name} shows no text of its own`);
    }
  });
});

describe("dashboard link feedback", () => {
  it("sidebar and top bar links show a spinner and do not prefetch", () => {
    const navLink = read("src/components/NavLink.tsx");
    assert.match(navLink, /<Link href=\{href\} prefetch=\{false\}[^>]*>\s*\{children\}\s*<LinkPending \/>\s*<\/Link>/);
    const pending = read("src/components/LinkPending.tsx");
    assert.match(pending, /^"use client";/);
    assert.match(pending, /import \{ useLinkStatus \} from "next\/link";/);
    // Always rendered at a fixed size, so it never moves the link's text; CSS fades it in.
    assert.match(pending, /<span aria-hidden="true" className=\{pending \? "link-pending is-pending" : "link-pending"\} \/>/);
  });

  it("every link in a tab strip, filter or pager shows the spinner", () => {
    // These links only change the query string: Next.js keeps the old page on screen, without a
    // skeleton, until the new one has loaded.
    const blocks = /className="(?:[^"]*\s)?(?:segmented|underline-tabs|review-tabs|sales-presets|pager|tabs)(?:\s[^"]*)?"[\s\S]*?<\/(?:nav|ul|p)>/g;
    let checked = 0;
    for (const file of pageFiles(dashboard)) {
      const source = readFileSync(file, "utf8").replace(/\r\n/g, "\n");
      for (const block of source.match(blocks) ?? []) {
        for (const link of links(block)) {
          checked += 1;
          assert.match(link.children, /<LinkPending \/>\s*$/, `${file}: ${link.attributes.trim()}`);
        }
      }
    }
    assert.ok(checked >= 20, `expected the tab, filter and pager links of the dashboard, found ${checked}`);
  });

  it("does not prefetch links whose page would render an event or organization layout", () => {
    // A prefetch renders the target down to its first loading boundary, so an event card would
    // make the website server load the event layout (and ask the API) for every card on screen.
    const events = read("src/app/dashboard/o/[orgId]/(org)/page.tsx");
    const cardLinks = links(events).filter((link) => link.attributes.includes("eventHref"));
    assert.equal(cardLinks.length, 4);
    for (const link of cardLinks) assert.match(link.attributes, /prefetch=\{false\}/, link.attributes);

    const review = read("src/app/dashboard/o/[orgId]/events/[eventId]/review/page.tsx");
    const rows = links(review).filter((link) => link.attributes.includes('className="runner-row"'));
    assert.equal(rows.length, 1);
    assert.match(rows[0]!.attributes, /prefetch=\{false\}/);

    const layout = read("src/app/dashboard/o/[orgId]/events/[eventId]/layout.tsx");
    const back = links(layout).filter((link) => link.attributes.includes("href={orgBase}"));
    assert.equal(back.length, 2);
    for (const link of back) assert.match(link.attributes, /prefetch=\{false\}/);

    const sales = read("src/app/dashboard/o/[orgId]/events/[eventId]/sales/page.tsx");
    assert.match(sales, /<Link href=\{`\/dashboard\/o\/\$\{org\.id\}\/payouts`\} prefetch=\{false\}>/);
    // The CSV export stays a plain download link; a plain <a> to a page reloads the whole dashboard.
    assert.doesNotMatch(sales, /<a [^>]*href=\{`\/dashboard\//);
  });

  it("shows a pending link only after a short delay, and still for reduced motion", () => {
    const css = read("src/app/globals.css");
    // Hidden unless pending; then, after .12s, the sidebar spinner, the dimmed link and the top bar.
    assert.match(css, /\.link-pending \{ display: none; \}/);
    assert.match(css, /\.sidebar-nav \.link-pending\.is-pending \{ animation: link-pending-spinner \.15s ease \.12s forwards, spin /);
    assert.match(css, /a:has\(> \.link-pending\.is-pending\):not\(\.sidebar-nav a\) \{ cursor: progress; animation: link-pending-dim \.15s ease \.12s forwards; \}/);
    assert.match(css, /body:has\(\.link-pending\.is-pending\)::before \{[^}]*position: fixed;[^}]*opacity: 0;[^}]*animation: link-pending-bar-in \.15s ease \.12s forwards, /);
    // The global reduced-motion rule stops every animation, fade-ins included: show the end states.
    const reduced = css.slice(css.lastIndexOf("@media (prefers-reduced-motion: reduce) {"));
    assert.match(reduced, /\.skel \{ background: #e9eee2; \}/);
    assert.match(reduced, /\.sidebar-nav \.link-pending\.is-pending \{ opacity: \.75; \}/);
    assert.match(reduced, /a:has\(> \.link-pending\.is-pending\):not\(\.sidebar-nav a\) \{ opacity: \.6; \}/);
    assert.match(reduced, /body:has\(\.link-pending\.is-pending\)::before \{ opacity: 1; background-size: 100% 100%; \}/);
  });
});

describe("event reads", () => {
  it("asks the API for an event once per render, after the role check", () => {
    const staff = read("src/server/staff.ts");
    assert.match(staff, /const readEvent = cache\(async \(eventId: string\): Promise<OrganizerEvent> => \{/);
    const start = staff.indexOf("export async function requireEvent(");
    const body = staff.slice(start, staff.indexOf("\n}\n", start));
    assert.ok(body.indexOf("decideAccess(") > 0 && body.indexOf("decideAccess(") < body.indexOf("readEvent("));
    assert.doesNotMatch(body, /client\.get</);
    assert.match(body, /if \(event\.organizationId !== decision\.org\.id\) notFound\(\);/);
  });
});
