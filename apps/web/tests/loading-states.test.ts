import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-013: dashboard loading states. A loading.tsx boundary shows a skeleton the moment a link is
// clicked. Links that keep the page on screen while the next one loads (tabs, filters, pagers),
// and links that skip prefetching because their prefetch would render a whole layout, carry a
// hidden LinkPending marker that the stylesheet turns into delayed pending feedback.

const web = fileURLToPath(new URL("..", import.meta.url));
const app = join(web, "src", "app");
const dashboard = join(app, "dashboard");
const normalize = (text: string): string => text.replace(/\r\n/g, "\n");
const read = (path: string): string => normalize(readFileSync(join(web, path), "utf8"));
const slash = (path: string): string => path.split("\\").join("/");

/** The only loading.tsx files under src/app, by folder under src/app/dashboard, and the skeleton
 * that fits the layout around each. */
const BOUNDARIES: Record<string, string> = {
  admin: "AdminPageSkeleton",
  "admin/events": "AdminPageSkeleton",
  "o/[orgId]": "ShellSkeleton",
  "o/[orgId]/(org)": "OrgPageSkeleton",
  "o/[orgId]/events/[eventId]": "EventPageSkeleton",
  "o/[orgId]/events/[eventId]/details": "EventPageSkeleton",
  "o/[orgId]/events/[eventId]/review": "EventPageSkeleton",
  "o/[orgId]/events/[eventId]/sales": "EventPageSkeleton",
};

function subfolders(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).filter((entry) => entry.isDirectory()).map((entry) => join(dir, entry.name));
}

function folders(dir: string): string[] {
  return [dir, ...subfolders(dir).flatMap(folders)];
}

function hasPageBelow(dir: string): boolean {
  return subfolders(dir).some((sub) => existsSync(join(sub, "page.tsx")) || hasPageBelow(sub));
}

/** The page.tsx and layout.tsx files below a folder. */
function routeFiles(dir: string): string[] {
  return folders(dir).flatMap((folder) => ["page.tsx", "layout.tsx"].map((name) => join(folder, name))).filter((file) => existsSync(file));
}

/** Every <Link ...>...</Link> in a source, as its attributes and its children. */
function links(source: string): { attributes: string; children: string }[] {
  return [...source.matchAll(/<Link\b([^>]*)>([\s\S]*?)<\/Link>/g)].map((match) => ({
    attributes: match[1] ?? "",
    children: match[2] ?? "",
  }));
}

const hasMarker = (link: { children: string }): boolean => /<LinkPending \/>\s*$/.test(link.children);

type Rendered = { skeletons: Record<string, string>; boundaries: Record<string, string> };
let rendered: Rendered | undefined;

/** Renders the four skeletons and each loading.tsx in a child process (react-dom/server needs the
 * default export conditions, not react-server). */
function render(): Rendered {
  if (rendered) return rendered;
  const files = Object.keys(BOUNDARIES).map((folder) => join(dashboard, folder, "loading.tsx"));
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { pathToFileURL } from "node:url";
    import * as skeletons from "./src/components/Skeletons.tsx";
    const out = { skeletons: {}, boundaries: {} };
    for (const name of ["EventPageSkeleton", "OrgPageSkeleton", "ShellSkeleton", "AdminPageSkeleton"]) {
      out.skeletons[name] = renderToStaticMarkup(createElement(skeletons[name]));
    }
    for (const file of JSON.parse(process.argv[1])) {
      const loading = await import(pathToFileURL(file).href);
      out.boundaries[file] = renderToStaticMarkup(createElement(loading.default));
    }
    process.stdout.write(JSON.stringify(out));
  `, JSON.stringify(files)], { cwd: web, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  const out = JSON.parse(result.stdout) as { skeletons: Record<string, string>; boundaries: Record<string, string> };
  const boundaries = Object.fromEntries(
    Object.keys(BOUNDARIES).map((folder) => [folder, out.boundaries[join(dashboard, folder, "loading.tsx")] ?? ""]),
  );
  rendered = { skeletons: out.skeletons, boundaries };
  return rendered;
}

/** The declarations of the first rule for `selector` inside `scope` (a CSS text), by property. */
function declarations(scope: string, selector: string): Record<string, string> {
  const start = scope.indexOf(`${selector} {`);
  assert.ok(start >= 0, `no rule for ${selector}`);
  const body = scope.slice(scope.indexOf("{", start + selector.length) + 1, scope.indexOf("}", start));
  return Object.fromEntries(
    body.split(";").map((declaration) => declaration.trim()).filter(Boolean).map((declaration) => {
      const colon = declaration.indexOf(":");
      return [declaration.slice(0, colon).trim(), declaration.slice(colon + 1).trim()];
    }),
  );
}

/** A CSS text without its @media blocks. */
function withoutMedia(css: string): string {
  let out = css;
  for (let start = out.indexOf("@media"); start >= 0; start = out.indexOf("@media")) {
    let depth = 0;
    let end = out.indexOf("{", start);
    for (; end < out.length; end += 1) {
      if (out[end] === "{") depth += 1;
      if (out[end] === "}" && --depth === 0) break;
    }
    out = out.slice(0, start) + out.slice(end + 1);
  }
  return out;
}

/** The body of the `@media <query> {...}` block of a CSS text that has a rule for `selector`. */
function mediaBlock(css: string, query: string, selector: string): string {
  for (let start = css.indexOf(`@media ${query} {`); start >= 0; start = css.indexOf(`@media ${query} {`, start + 1)) {
    const open = css.indexOf("{", start);
    let depth = 0;
    let end = open;
    for (; end < css.length; end += 1) {
      if (css[end] === "{") depth += 1;
      if (css[end] === "}" && --depth === 0) break;
    }
    const body = css.slice(open + 1, end);
    if (body.includes(`${selector} {`)) return body;
  }
  throw new Error(`no @media ${query} with a rule for ${selector}`);
}

describe("dashboard loading boundaries", () => {
  it("has exactly the reviewed boundaries", () => {
    // A boundary streams everything below it, so a redirect or refusal thrown below one answers
    // 200 instead of 307 or 404. A new one (src/app/loading.tsx above all, or one above the
    // dashboard root redirect) needs that check first.
    const found = folders(app).filter((folder) => existsSync(join(folder, "loading.tsx"))).map((folder) => slash(relative(dashboard, folder)));
    assert.deepEqual(found.sort(), Object.keys(BOUNDARIES).sort());
  });

  it("each boundary renders the skeleton that fits the layout around it", () => {
    const { skeletons, boundaries } = render();
    for (const [folder, skeleton] of Object.entries(BOUNDARIES)) {
      assert.ok(skeletons[skeleton], skeleton);
      assert.equal(boundaries[folder], skeletons[skeleton], folder);
    }
  });

  it("keeps the dashboard's redirect and its refusals above every boundary", () => {
    assert.match(read("src/app/dashboard/page.tsx"), /redirect\(/);
    assert.match(read("src/app/dashboard/layout.tsx"), /requireViewer\(\)/);
    assert.match(read("src/app/dashboard/o/[orgId]/layout.tsx"), /await requireOrg\(/);
    // Admin pages check for a platform admin themselves; the layout refuses first, outside the
    // admin boundary, so a non-admin still gets a 404.
    const admin = read("src/app/dashboard/admin/layout.tsx");
    const refusal = admin.indexOf("if (!viewer.platformAdmin) notFound();");
    assert.ok(refusal > admin.indexOf("await requireViewer()") && refusal < admin.indexOf("return ("), "admin layout refuses before rendering");
    for (const page of ["admin/page.tsx", "admin/jobs/page.tsx", "admin/payouts/page.tsx"]) {
      assert.match(read(`src/app/dashboard/${page}`), /if \(!viewer\.platformAdmin\) notFound\(\);/, page);
    }
  });

  it("gives every page that links to pages below it a boundary of its own", () => {
    // Next.js shows the loading.tsx of the folder where the old and new routes part, so a section
    // with sub-pages (a runner, an order) needs one beside its own page.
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

    const { skeletons } = render();
    const mains = (markup = ""): number => markup.match(/<main\b/g)?.length ?? 0;
    assert.equal(mains(skeletons.EventPageSkeleton), 0);
    assert.equal(mains(skeletons.OrgPageSkeleton), 0);
    assert.equal(mains(skeletons.ShellSkeleton), 1);
    assert.match(skeletons.ShellSkeleton ?? "", /^<aside class="sidebar skel-sidebar" aria-hidden="true">/);
    assert.match(skeletons.ShellSkeleton ?? "", /<main id="main-content" class="app-main">/);
    assert.equal(mains(skeletons.AdminPageSkeleton), 1);
    assert.match(skeletons.AdminPageSkeleton ?? "", /^<main id="main-content" class="app-main">/);
  });

  it("announces loading once and hides the placeholder shapes from assistive technology", () => {
    for (const [name, markup] of Object.entries(render().skeletons)) {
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
  it("sidebar and top bar links keep the default prefetch and carry the pending marker", () => {
    // The default prefetch fetches only the route tree for these targets, and a known route tree
    // is what lets the skeleton show at once; without it the click waits for the server.
    const navLink = read("src/components/NavLink.tsx");
    assert.match(navLink, /<Link href=\{href\} className=\{className\}[^>]*>\s*\{children\}\s*<LinkPending \/>\s*<\/Link>/);
    assert.doesNotMatch(navLink, /prefetch=/);
    const pending = read("src/components/LinkPending.tsx");
    assert.match(pending, /^"use client";/);
    assert.match(pending, /import \{ useLinkStatus \} from "next\/link";/);
    // Always rendered and hidden, so it never moves the link's text; the stylesheet reads it.
    assert.match(pending, /<span aria-hidden="true" className=\{pending \? "link-pending is-pending" : "link-pending"\} \/>/);
  });

  it("links that keep the page on screen carry the pending marker", () => {
    // These links only change the query string: Next.js keeps the old page on screen, without a
    // skeleton, until the new one has loaded. Each page builds them with its own URL helper.
    const samePage: Record<string, RegExp> = {
      "o/[orgId]/(org)/page.tsx": /href=\{(href\(|moreHref\(|base\})/,
      "o/[orgId]/events/[eventId]/photos/page.tsx": /href=\{filterHref\(/,
      "o/[orgId]/events/[eventId]/review/page.tsx": /href=\{runnerListHref\(/,
      "o/[orgId]/events/[eventId]/review/runners/[registrationId]/page.tsx": /href=\{(here\(|correctHref\}|runnerHref\(base, runnerId,)/,
      "o/[orgId]/events/[eventId]/roster/page.tsx": /href=\{(rosterPath\(|`\$\{base\}\/roster`\})/,
      "o/[orgId]/events/[eventId]/sales/page.tsx": /href=\{salesHref\(/,
      "o/[orgId]/events/[eventId]/sales/orders/[orderId]/page.tsx": /href=\{self\}/,
      "admin/jobs/page.tsx": /href=(\{`\/dashboard\/admin\/jobs\?|"\/dashboard\/admin\/jobs")/,
    };
    for (const [file, pattern] of Object.entries(samePage)) {
      const matched = links(read(join("src/app/dashboard", file))).filter((link) => pattern.test(link.attributes));
      assert.ok(matched.length > 0, `${file}: no link matches ${pattern}`);
      for (const link of matched) assert.ok(hasMarker(link), `${file}: ${link.attributes.trim()}`);
    }
  });

  it("links whose prefetch would render an event or organization layout do not prefetch, and carry the marker", () => {
    // A prefetch renders its target down to the first loading boundary: from an organization page
    // an event link renders the event layout, and from an event page a link to an organization
    // page renders the organization layout (session, viewer and API calls), once per link on screen.
    let checked = 0;
    for (const file of routeFiles(join(dashboard, "o", "[orgId]", "events"))) {
      for (const link of links(normalize(readFileSync(file, "utf8")))) {
        if (/href=\{[^}]*\b(orgBase|org\.id|orgId)\b/.test(link.attributes) && !/\/events\b/.test(link.attributes)) {
          checked += 1;
          assert.match(link.attributes, /prefetch=\{false\}/, `${file}: ${link.attributes.trim()}`);
          assert.ok(hasMarker(link), `${file}: ${link.attributes.trim()}`);
        }
      }
    }
    for (const file of routeFiles(join(dashboard, "o", "[orgId]", "(org)"))) {
      for (const link of links(normalize(readFileSync(file, "utf8")))) {
        if (/eventHref|event\.id|\/events\/\$\{/.test(link.attributes)) {
          checked += 1;
          assert.match(link.attributes, /prefetch=\{false\}/, `${file}: ${link.attributes.trim()}`);
          assert.ok(hasMarker(link), `${file}: ${link.attributes.trim()}`);
        }
      }
    }
    // Event layout back link and breadcrumb, payouts, invite staff; the two links of an event row
    // (its name and its next step; P6-017 replaced the four-link card with a board row); the
    // overview's own breadcrumb (P6-020: the overview draws its own event head); the event Staff
    // page's two Invite someone links (P6-024: the head's and the 'No one to add yet' one).
    assert.equal(checked, 8);
    // The workspace switcher's links prefetch another workspace's (or the admin) layout, but only
    // once its menu is opened: they sit inside the closed <details>.
    const sidebar = read("src/components/Sidebar.tsx");
    const open = sidebar.indexOf('<details className="workspace-switcher">');
    const close = sidebar.indexOf("</details>", open);
    for (const link of ["<Link href={`/dashboard/o/${org.id}`}>", '<Link href="/dashboard/admin">']) {
      const at = sidebar.indexOf(link);
      assert.ok(open > 0 && at > open && at < close, `${link} is inside the workspace menu`);
    }
  });

  it("runner and order rows keep the default prefetch and carry the marker", () => {
    // The default prefetch fetches only the route tree of a runner or order page, which lets its
    // skeleton show at once; the marker covers a click before that prefetch has finished.
    const rows: [string, string][] = [
      ["o/[orgId]/events/[eventId]/review/page.tsx", 'className={runner.waiting ? "hm-rv-runner is-wait" : "hm-rv-runner"}'],
      ["o/[orgId]/events/[eventId]/sales/page.tsx", 'className="order-link"'],
    ];
    for (const [file, className] of rows) {
      const found = links(read(join("src/app/dashboard", file))).filter((link) => link.attributes.includes(className));
      assert.equal(found.length, 1, file);
      assert.doesNotMatch(found[0]?.attributes ?? "", /prefetch=/, file);
      assert.ok(found[0] && hasMarker(found[0]), file);
    }
  });

  it("a plain <a> does not reload the dashboard", () => {
    // The CSV export stays a plain download link.
    for (const file of routeFiles(dashboard)) {
      assert.doesNotMatch(normalize(readFileSync(file, "utf8")), /<a [^>]*href=\{`\/dashboard\//, file);
    }
  });

  it("shows pending feedback only after a short delay, also with reduced motion", () => {
    const css = read("src/app/globals.css");
    assert.equal(declarations(css, ".link-pending").display, "none");
    const dim = declarations(css, "a:has(> .link-pending.is-pending)");
    assert.equal(dim.animation, "link-pending-dim .15s ease .12s forwards");
    // The progress cursor is part of the delayed animation, not of the rule.
    assert.equal(dim.cursor, undefined);
    assert.deepEqual(declarations(css, "@keyframes link-pending-dim { to"), { opacity: ".6", cursor: "progress" });
    const bar = declarations(css, "body:has(.link-pending.is-pending)::before");
    assert.equal(bar.position, "fixed");
    assert.equal(bar.opacity, "0");
    assert.match(bar.animation ?? "", /^link-pending-bar-in \.15s ease \.12s forwards, /);
    // Wide screens: the sidebar shows a spinner after the same delay, instead of dimming. Narrow
    // sidebars have no room for it (long labels), so the spinner exists only in that media query.
    assert.doesNotMatch(withoutMedia(css), /\.sidebar-nav \.link-pending/);
    const wide = mediaBlock(css, "(min-width: 861px)", ".sidebar-nav .link-pending.is-pending");
    assert.equal(declarations(wide, ".sidebar-nav a:has(> .link-pending.is-pending)").animation, "none");
    assert.match(declarations(wide, ".sidebar-nav .link-pending.is-pending").animation ?? "", /^link-pending-spinner \.15s ease \.12s forwards, spin /);
    // The global reduced-motion rule stops every animation; zero-length ones keep the delay.
    const reduced = mediaBlock(css, "(prefers-reduced-motion: reduce)", "body:has(.link-pending.is-pending)::before");
    assert.equal(declarations(reduced, ".skel").background, "#e9eee2");
    assert.equal(declarations(reduced, "a:has(> .link-pending.is-pending)").animation, "link-pending-dim 0s .12s forwards !important");
    assert.equal(declarations(reduced, "body:has(.link-pending.is-pending)::before").animation, "link-pending-bar-in 0s .12s forwards !important");
    const reducedWide = mediaBlock(css, "(prefers-reduced-motion: reduce) and (min-width: 861px)", ".sidebar-nav .link-pending.is-pending");
    assert.equal(declarations(reducedWide, ".sidebar-nav .link-pending.is-pending").animation, "link-pending-spinner 0s .12s forwards !important");
  });
});

describe("event reads", () => {
  it("asks the API for an event once per render, after the role check", () => {
    // Source checks: react's cache() only memoizes inside a server render, which these tests do
    // not run.
    const staff = read("src/server/staff.ts");
    assert.match(staff, /const readEvent = cache\(async \(eventId: string\): Promise<OrganizerEvent> => \{/);
    const start = staff.indexOf("export async function requireEvent(");
    const body = staff.slice(start, staff.indexOf("\n}\n", start));
    assert.ok(body.indexOf("decideAccess(") > 0 && body.indexOf("decideAccess(") < body.indexOf("readEvent("));
    assert.doesNotMatch(body, /client\.get</);
    assert.match(body, /if \(event\.organizationId !== decision\.org\.id\) notFound\(\);/);
  });
});
