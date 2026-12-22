import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-017: the staff shell (ink sidebar) and the organization's events page, from the approved
// round 13, 13b and 13c boards. A visual rebuild: the data, filters, search, paging, roles and
// wording of the live page stay.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const page = read("src/app/dashboard/o/[orgId]/(org)/page.tsx");
const css = read("src/app/dashboard/o/[orgId]/(org)/events.css");
const globals = read("src/app/globals.css");
const squash = (s: string) => s.replace(/\s+/g, " ");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? sources(path) : /\.(tsx?|css)$/.test(path) ? [path] : [];
  });
}

/** The declarations of the first rule whose selector is exactly `selector`. */
function rule(source: string, selector: string): string {
  const at = source.indexOf(`${selector} {`);
  assert.ok(at >= 0, `${selector} rule exists`);
  return source.slice(at, source.indexOf("}", at));
}

describe("staff events page (P6-017)", () => {
  it("loads the same data the same way", () => {
    assert.match(page, /const \{ client, org \} = await requireOrg\(\(await params\)\.orgId\);/);
    assert.match(squash(page), /client\.get<Page<OrganizerEvent>>\("\/v1\/organizer\/events", \{ organizationId: org\.id, cursor \}\)/);
    assert.match(page, /const CURSOR = \/\^\[0-9a-f-\]\{36\}\$\/i;/);
    assert.match(page, /const status = eventFilter\(query\.status\);/);
    assert.match(page, /const term = searchTerm\(query\.q\);/);
    assert.match(page, /const canManage = roleAllows\(org\.role, "manage"\);/);
    assert.match(page, /const title = org\.role === "photographer" \? "Your events" : "Events";/);
    assert.match(page, /<Flash params=\{query\} \/>/);
  });

  it("keeps the four figures, the filters with counts, the search and the pager", () => {
    for (const text of ["Live events", "Next event", "None scheduled", "Set a start date on a draft", "Archived", "Galleries closed",
      '{wholeList ? "All events" : "On this page"}', '"Assigned to you" : "In this workspace"', 'counts.draft === 1 ? "draft" : "drafts"} in progress']) {
      assert.ok(page.includes(text), text);
    }
    assert.match(page, /<nav aria-label="Filter events by status">/);
    assert.match(page, /EVENT_FILTERS\.map\(\(filter\) =>/);
    assert.match(page, /aria-current=\{status === filter \? "page" : undefined\}/);
    assert.match(page, /<form className="hm-ev-find" action=\{base\} method="get" role="search">/);
    assert.match(page, /<input type="search" name="q" defaultValue=\{term \?\? ""\} placeholder="Search events" maxLength=\{100\} \/>/);
    assert.match(page, /\{cursor \? <input type="hidden" name="cursor" value=\{cursor\} \/> : null\}/);
    assert.match(page, /\{status \? <input type="hidden" name="status" value=\{status\} \/> : null\}/);
    assert.match(page, />First page<LinkPending \/>/);
    assert.match(page, /href=\{moreHref\(events\.nextCursor\)\}>More events<LinkPending \/>/);
    assert.match(page, /You see only the events you are assigned to\./);
  });

  it("keeps every state's wording", () => {
    for (const text of ['"No more events"', '"No events yet"', '"No events are assigned to you yet"', '"You have reached the end of the list."',
      '"Create your first event. It stays a private draft until you publish it."',
      '"An owner or admin of this organization needs to assign you to an event."', ">Create an event</Link>",
      "<h2>No matching events</h2>", "<p>Try another filter or search.</p>", "Show all events<LinkPending />"]) {
      assert.ok(page.includes(text), text);
    }
    // Only owners and admins get New event and Create an event; the header button turns quiet when the list is empty.
    assert.match(page, /\{canManage \? \(\s*<Link className=\{`hm-btn hm-btn--small \$\{none && !cursor \? "hm-btn--secondary" : "hm-btn--primary"\} hm-ev__new`\} href=\{`\$\{base\}\/events\/new`\}>/);
    assert.match(page, /\{canManage && !cursor \? <Link className="hm-btn hm-btn--primary hm-btn--small" href=\{`\$\{base\}\/events\/new`\}>Create an event<\/Link> : null\}/);
  });

  it("shows each event as a board row with its status and next step", () => {
    assert.match(page, /<caption className="visually-hidden">\{title\} in \{org\.name\}<\/caption>/);
    assert.match(page, /<th scope="col">Event<\/th><th scope="col">Date<\/th><th scope="col">Gallery<\/th><th scope="col">Status<\/th><th scope="col">Next step<\/th>/);
    assert.match(page, /const step = eventNextStep\(event, canManage\);/);
    assert.match(page, /const stepLabel = event\.status === "published" \? "Open the event" : step\.label;/);
    // Archived galleries have no next step: the words, not a link.
    assert.match(page, /event\.status === "archived" \? \(\s*<span className="hm-ev-row__unset">\{step\.label\}<\/span>/);
    assert.match(page, /href=\{step\.path \? `\$\{eventHref\}\/\$\{step\.path\}` : eventHref\} prefetch=\{false\}>\s*\{stepLabel\}<span className="visually-hidden">: \{event\.name\}<\/span>/);
    // The cover comes through the staff branding route, only when the event has one.
    assert.match(page, /event\.hasCover \? \(\s*<span className="hm-photo hm-ev-row__cover">/);
    assert.match(page, /<img src=\{`\$\{eventHref\}\/branding\/cover`\} alt="" loading="lazy" decoding="async" \/>/);
    assert.match(page, />No cover<\/span>/);
    assert.match(page, /return <span className=\{`hm-ev-status hm-ev-status--\$\{tone\}`\}>\{status === "published" \? "Live" : statusLabel\(status\)\}<\/span>;/);
    assert.match(page, /if \(!iso\) return "Date not set";/);
    assert.match(page, /<span className="hm-ev-row__gal">\{gallery\} gallery<\/span>/);
  });

  it("keeps the role, filter, paging and figure rules", () => {
    // Photographers must not get owners' next steps: the row is told the viewer's real role.
    assert.match(page, /<EventRow key=\{event\.id\} event=\{event\} base=\{base\} canManage=\{canManage\} \/>/);
    assert.match(page, /const shown = filterEvents\(events\.items, status, term\);/);
    assert.match(page, /const counts = countByStatus\(events\.items\);/);
    assert.match(page, /const upcoming = nextUpcoming\(events\.items, new Date\(\)\);/);
    assert.match(page, /const wholeList = !cursor && !events\.nextCursor;/);
    // Filter links keep the page and the search; the next page keeps the filter and the search.
    assert.match(squash(page), /const params = new URLSearchParams\(\); if \(cursor\) params\.set\("cursor", cursor\); const s = next\.status === undefined \? status : next\.status; const q = next\.q === undefined \? term : next\.q; if \(s\) params\.set\("status", s\); if \(q\) params\.set\("q", q\);/);
    assert.match(squash(page), /const params = new URLSearchParams\(\{ cursor: next \}\); if \(status\) params\.set\("status", status\); if \(term\) params\.set\("q", term\);/);
    assert.match(page, /<Link href=\{href\(\{ status: null \}\)\} aria-current=\{status === null \? "page" : undefined\}>/);
    // The All tab counts every loaded event, not the filtered ones.
    assert.match(squash(page), /aria-current=\{status === null \? "page" : undefined\}> All <span>\{events\.items\.length\}<\/span>/);
    // Show all events clears the search too; First page drops the cursor.
    assert.match(page, /href=\{href\(\{ status: null, q: null \}\)\}>Show all events/);
    assert.match(page, /href=\{base\}>First page<LinkPending \/>/);
    // The first figure's note follows the viewer's role.
    assert.match(page, /\{org\.role === "photographer" \? "Assigned to you" : "In this workspace"\}/);
    assert.match(page, /\{org\.role === "photographer" \? \(\s*<p className="hm-ev-note">You see only the events you are assigned to\.<\/p>/);
    // Each figure shows its own count.
    assert.match(squash(page), /<dt>Live events<\/dt> <dd className="hm-ev-stats__fig">\{counts\.published\}<\/dd>/);
    assert.match(squash(page), /<dt>Archived<\/dt> <dd className="hm-ev-stats__fig">\{counts\.archived\}<\/dd>/);
    assert.match(squash(page), /<dd className="hm-ev-stats__fig">\{events\.items\.length\}<\/dd>/);
    assert.match(page, /<Link href=\{href\(\{ status: filter \}\)\}/);
    assert.match(page, /\{EVENT_FILTER_LABEL\[filter\]\} <span>\{counts\[filter\]\}<\/span>/);
    // Chip and row tones follow the status: live, draft, everything else archived.
    assert.equal(page.match(/status === "published" \? "live" : (event\.)?status === "draft" \? "draft" : "archived"/g)?.length, 2);
  });

  it("styles the status chips and the strip from the board", () => {
    assert.match(rule(css, ".hm-ev-status--live"), /background: var\(--color-accent\); color: var\(--color-accent-ink\)/);
    assert.match(rule(css, ".hm-ev-status--draft"), /border: var\(--rule-hair\) solid var\(--color-ink\)/);
    assert.match(rule(css, ".hm-ev-stats"), /border-block: var\(--rule-bar\) solid var\(--color-ink\)/);
    // The old table look (uppercase tinted headings) must not leak into the board.
    assert.match(rule(css, ".hm .hm-ev-board th"), /background: transparent; letter-spacing: 0; text-transform: none;/);
  });
});

describe("staff shell (P6-017)", () => {
  it("draws the sidebar in ink with on-ink links and a lime focus ring", () => {
    assert.match(rule(globals, ".sidebar"), /background: var\(--color-ink\); color: var\(--color-on-ink\)/);
    assert.match(rule(globals, ".sidebar :focus-visible"), /outline: 2px solid var\(--color-focus-on-ink\)/);
    assert.match(rule(globals, ".sidebar-nav a"), /color: var\(--color-on-ink-2\)/);
    assert.match(rule(globals, '.sidebar-nav a[aria-current="page"]'), /background: var\(--color-ink-2\); color: var\(--color-on-ink\); font-weight: 600/);
    assert.match(rule(globals, ".sidebar .brand"), /color: var\(--color-on-ink\); --brand-accent: var\(--color-accent\)/);
    assert.match(rule(globals, ".app-shell"), /background: var\(--color-paper\)/);
    // The old light sidebar is gone.
    assert.ok(!globals.includes("background: #f7f9f2"), "old workspace card tint");
  });

  it("restyles the error and no-workspace states with their live wording", () => {
    const error = read("src/app/dashboard/error.tsx");
    assert.match(error, /<main id="main-content" className="hm hm-err-staff">/);
    assert.doesNotMatch(error, /error\.(message|stack|digest)/);
    assert.match(squash(error), /That did not work\. Try again, or go back to the dashboard\. If you were uploading a roster file, it must be under 5 MB\./);
    assert.match(error, /onClick=\{\(\) => reset\(\)\}>Try again<\/button>/);
    assert.match(error, /href="\/dashboard">Back to the dashboard</);
    const home = read("src/app/dashboard/page.tsx");
    assert.match(home, /if \(target\) redirect\(target\);/);
    assert.match(home, /<h1>No workspace yet<\/h1>/);
    assert.match(squash(home), /Your account has no active organization membership\. If an owner has invited you, accept the invitation to get access\./);
    assert.match(home, /href="\/invitations">Check invitations</);
  });

  it("ships none of the dashboard board's sample content", () => {
    const samples = /Rivertown Runners|New Year 5K|Spring Half Marathon|organizer@example\.invalid|Lahore, Liberty Market|City Half Marathon|Riverside Marathon|Downtown 10K|Night Run 5K|Lakeside Marathon|Riverside Park|Lakeside Promenade|Old Town\b/;
    for (const path of sources(join(WEB, "src"))) assert.doesNotMatch(readFileSync(path, "utf8"), samples, path);
  });
});
