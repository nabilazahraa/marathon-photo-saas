import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";

// P6-019: the organizer's event overview and the event shell (sidebar card, grouped links and the
// heading), from the approved round 15, 15b and 15c boards. A visual rebuild: the data, roles,
// status actions, confirmations, checklist, figures and wording of the live page stay.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const page = read(`${DIR}/page.tsx`);
const layout = read(`${DIR}/layout.tsx`);
const css = read(`${DIR}/overview.css`);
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

describe("event overview data and roles (P6-019 keeps P6-008)", () => {
  it("loads the same figures the same way, each one optional", () => {
    assert.match(page, /const \{ client, org, event \} = await requireEvent\(orgId, eventId\);/);
    assert.match(squash(page), /const \[races, progress, usage, sales, prices, staff, face\] = await Promise\.all\(\[ load\(client\.get<Page<Race>>\(`\$\{api\}\/races`\)\), can\.review \? optional\(client\.get<PipelineProgress>\(`\$\{api\}\/pipeline-progress`\)\) : skip, can\.billing \? optional\(client\.get<Usage>\(`\$\{api\}\/usage`\)\) : skip, can\.billing \? optional\(client\.get<SalesTotals>\(`\$\{api\}\/orders`\)\) : skip, can\.billing && can\.manage \? optional\(client\.get<Page<Price>>\(`\$\{api\}\/pricing`\)\) : skip, can\.staff \? optional\(client\.get<Page<StaffAssignment>>\(`\$\{api\}\/staff`\)\) : skip, can\.manage \? optional\(client\.get<FaceSettings>\(`\$\{api\}\/face-settings`\)\) : skip, \]\);/);
    assert.match(page, /if \(error instanceof ApiError && error\.status === 401\) redirect\("\/auth\/expired"\);/);
    assert.match(page, /unstable_rethrow\(error\);/);
    for (const capability of ["manage", "review", "billing", "staff", "roster", "upload"]) {
      assert.ok(page.includes(`${capability}: roleAllows(org.role, "${capability}"),`), capability);
    }
    assert.match(page, /const transitions = can\.manage \? \(NEXT_STATUS\[event\.status\] \?\? \[\]\) : \[\];/);
  });

  it("keeps the status actions, their confirmations and the status sentences", () => {
    for (const text of [
      'draft: [{ status: "published", label: "Publish event" }]',
      '{ status: "draft", label: "Unpublish", confirm: "Unpublish this event? It will disappear from the public event directory until you publish it again." }',
      '{ status: "archived", label: "Archive", confirm: "Archive this event? It will be removed from the public event directory." }',
      'draft: "This event is a private draft. Publishing lists it in the public event directory; a start time is required first."',
      'published: "This event is live in the public event directory."',
      'archived: "This event is archived and no longer listed publicly."',
    ]) assert.ok(page.includes(text), text);
    assert.match(page, /<p className="hm-ov__status">\{STATUS_NOTE\[event\.status\] \?\? ""\}<\/p>/);
    assert.match(squash(page), /<form key=\{t\.status\} action=\{changeEventStatus\}> \{ids\} <input type="hidden" name="status" value=\{t\.status\} \/>/);
    assert.match(page, /<input type="hidden" name="organizationId" value=\{org\.id\} \/>/);
    assert.match(page, /<input type="hidden" name="eventId" value=\{event\.id\} \/>/);
    assert.match(page, /<ConfirmButton confirm=\{t\.confirm\} className="hm-ov__plain">\{t\.label\}<\/ConfirmButton>/);
    assert.match(page, /\{event\.status === "published" \? \(\s*<Link className="hm-btn hm-btn--secondary hm-btn--small hm-ov__btn" href=\{`\/events\/\$\{event\.id\}`\}>/);
    assert.match(squash(page), /View runner page<span className="visually-hidden">, opens the public event page<\/span>/);
    assert.match(page, /<Flash params=\{await searchParams\} \/>/);
  });

  it("blocks Publish without a start date and says why on the page (round 15c)", () => {
    assert.match(page, /const needsDate = \(t: Transition\) => t\.status === "published" && !event\.startsAt;/);
    assert.match(page, /disabled=\{needsDate\(t\)\}/);
    assert.match(page, /title=\{event\.startsAt \? undefined : "Set a start date first"\}/);
    assert.match(page, /aria-describedby=\{needsDate\(t\) \? "publish-why" : undefined\}/);
    assert.match(squash(page), /\{transitions\.some\(needsDate\) \? \( <p className="hm-ov__why" id="publish-why"> Set a start date first\. <Link className="hm-link" href=\{`\$\{base\}\/details`\}>Add it in Details<\/Link> <\/p>/);
  });

  it("keeps the setup checklist for managers of a draft, with its meter and steps", () => {
    assert.match(page, /can\.manage && event\.status === "draft"\s*\? setupChecklist\(\{/);
    assert.match(page, /rosterHasRunners: can\.roster && usage \? usage\.registeredParticipantCount > 0 : null,/);
    assert.match(squash(page), /checkpoints: activeRaces\.reduce\( \(sum, race\) => sum \+ race\.checkpoints\.filter\(\(cp\) => cp\.status === "active"\)\.length, 0, \),/);
    assert.match(squash(page), /\? staff\.items\.filter\(\(a\) => a\.eventRole === "photographer" && a\.status === "active"\)\.length : null,/);
    assert.match(squash(page), /<h2 id="checklist-title">Get ready for race day<\/h2> <p className="hm-ov-sec__aside">\{done\} of \{steps\.length\} done\.<\/p>/);
    assert.match(page, /<span className="hm-ov-meter" role="img" aria-label=\{`\$\{done\} of \$\{steps\.length\} steps done`\}>/);
    assert.match(page, /\{steps\.map\(\(step, index\) => <span key=\{step\.key\} className=\{index < done \? "on" : undefined\} \/>\)\}/);
    assert.match(page, /<strong>\{step\.title\}\{step\.done \? <span className="visually-hidden"> \(done\)<\/span> : null\}<\/strong>/);
    assert.match(page, /<Link className="hm-link" href=\{`\$\{base\}\/\$\{step\.path\}`\}>\{step\.action\}<\/Link>/);
    assert.match(page, /\{step\.done \? <svg className="hm-ov-ico" viewBox="0 0 20 20"><path d="m5 10 3\.5 3\.5L15 7" \/><\/svg> : index \+ 1\}/);
  });

  it("shows the four figures, 'Not loaded' for one that failed, and one line per currency", () => {
    for (const text of [
      'label: "Photos published", value: figure(progress?.publishedCount), href: `${base}/photos`, action: "Photo library"',
      'label: "Photos processing", value: figure(progress?.processingCount), href: `${base}/photos`, action: "Photo library"',
      'label: "Runners on roster",',
      'value: figure(usage?.registeredParticipantCount),',
      '...(can.roster ? { href: `${base}/roster`, action: "Roster" } : {}),',
      'label: "Net sales", value: netSales, href: `${base}/sales`, action: "Sales and refunds"',
    ]) assert.ok(page.includes(text), text);
    assert.match(page, /const figure = \(value: number \| null \| undefined\) => \(value === null \|\| value === undefined \? null : value\);/);
    assert.match(squash(page), /if \(can\.review\) \{ tiles\.push\(\{ label: "Photos published"/);
    assert.match(squash(page), /if \(can\.billing\) \{ tiles\.push\(\{ label: "Runners on roster"/);
    assert.match(squash(page), /\? \["None yet"\] : sales\.totals\.map\(\(total\) => formatMoneyShort\(total\.netMinor, total\.currency\)\)/);
    assert.doesNotMatch(page, /\.join\(" · "\)/);
    assert.match(squash(page), /\{tile\.value === null \? \( <> <dd className="hm-ov-stats__fig hm-ov-stats__fig--text">Not loaded<\/dd> <dd className="hm-ov-stats__note">Reload to try again<\/dd> <\/>/);
    assert.match(page, /<dd className="hm-ov-stats__fig">\{count\(tile\.value\)\}<\/dd>/);
    assert.match(page, /\{tile\.value\.map\(\(line\) => <span key=\{line\}>\{line\}<\/span>\)\}/);
    assert.match(page, /<Link className="hm-link" href=\{tile\.href\}>\{tile\.action\}<span className="visually-hidden">, \{tile\.label\.toLowerCase\(\)\}<\/span><\/Link>/);
  });

  it("keeps the pipeline, the empty-pipeline sentence, Needs attention and the upload callout", () => {
    // Photos processed but not yet published, or still uploading, never read as "No photos yet".
    assert.match(squash(page), /const noPhotos = progress !== null && progress\.uploadAttemptCount <= 0 && progress\.acceptedPhotoCount <= 0 && segments\.every\(\(segment\) => segment\.count <= 0\) && progress\.duplicateCount <= 0 && progress\.rejectedCount <= 0;/);
    assert.match(squash(page), /\{noPhotos \? \( <p>No photos yet\./);
    assert.match(page, /<p>No photos yet\. Photographers upload from Upload once the event has them assigned\.<\/p>/);
    assert.match(page, /<div className="hm-ov-lane" aria-hidden="true">/);
    assert.match(page, /<span key=\{segment\.key\} className=\{`hm-ov-k--\$\{segment\.key\}`\} style=\{\{ width: `\$\{segment\.percent\}%` \}\} \/>/);
    assert.match(squash(page), /Also: \{count\(progress\.duplicateCount\)\} duplicates skipped, \{count\(progress\.rejectedCount\)\} rejected\.\{" "\} <Link className="hm-link" href=\{`\$\{base\}\/photos`\}>Open photo library<\/Link>/);
    assert.match(page, /<span className="hm-ov-sec__aside">Updates when you reload<\/span>/);
    assert.match(page, /const failed = progress\?\.processingFailedCount \?\? 0;\n\s*const attention[^\n]*\n\s*if \(failed > 0\) \{/);
    assert.match(page, /if \(face && !face\.searchEnabled\) \{/);
    for (const text of [
      'text: `${count(failed)} photos failed processing`, href: `${base}/photos`, action: "Open the photo library"',
      'text: "Face search is off", href: `${base}/face-search`, action: "Record the attestation to turn it on"',
      "<p>Nothing needs you right now.</p>",
      "Add your photos for this event. They are checked and processed before anyone sees them.",
    ]) assert.ok(page.includes(text), text);
    assert.match(page, /\{can\.upload && !can\.review \? \(/);
    assert.match(page, /href=\{`\$\{base\}\/upload`\}>Open upload<\/Link>/);
  });

  it("draws each race as its course, with the live wording for empty races", () => {
    assert.match(page, /const activeRaces = races\.items\.filter\(\(race\) => race\.status === "active"\);/);
    assert.match(page, /const checkpoints = race\.checkpoints\.filter\(\(cp\) => cp\.status === "active"\);/);
    assert.match(page, /<ol className="hm-ov-track" aria-label="Checkpoints, in course order">/);
    assert.match(page, /<div className="hm-ov-track hm-ov-track--none"><p>No checkpoints yet<\/p><\/div>/);
    assert.match(page, /\{race\.distanceM === null \? "Distance not set" : `\$\{race\.distanceM\.toLocaleString\("en-GB"\)\} m`\}/);
    assert.match(squash(page), /No races yet\.\{can\.manage \? <> <Link className="hm-link" href=\{`\$\{base\}\/races`\}>Add the first race<\/Link>\.<\/> : null\}/);
    assert.match(page, /\{can\.manage \? <Link className="hm-link" href=\{`\$\{base\}\/races`\}>Edit races<\/Link> : null\}/);
  });
});

describe("event shell (round 15)", () => {
  it("puts the status, name, date and place on their own lines in the sidebar card, without the logo", () => {
    assert.match(squash(layout), /<Link className="sidebar-back" href=\{orgBase\} prefetch=\{false\}> <svg className="sidebar-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m12 5-5 5 5 5" \/><\/svg> All \{eventsLabel\.toLowerCase\(\)\} <LinkPending \/> <\/Link>/);
    assert.match(layout, /<span className="sidebar-event-status">\{statusLabel\(event\.status === "published" \? "live" : event\.status\)\}<\/span>/);
    assert.match(layout, /<span>\{shortDate\(event\.startsAt, event\.timezoneName\)\}<\/span>\n\s*\{event\.locationLabel \? <span>\{event\.locationLabel\}<\/span> : null\}/);
    assert.doesNotMatch(layout, /sidebar-event-logo|branding\/logo|<img| · /);
    assert.match(layout, /<div className="main-head main-head--event">/);
    assert.match(layout, /if \(!iso\) return "Date not set";/);
    assert.match(layout, /const eventsLabel = org\.role === "photographer" \? "Assigned events" : "Events";/);
    assert.match(layout, /<PageTitle items=\{groups\.flatMap\(\(group\) => group\.items\)\} fallback=\{event\.name\} \/>/);
  });

  it("styles the card, the grouped links and the heading from the board", () => {
    assert.match(rule(globals, ".sidebar-event.status-draft .sidebar-event-status"), /border-color: var\(--color-on-ink\); color: var\(--color-on-ink\)/);
    assert.match(rule(globals, ".sidebar-event.status-archived .sidebar-event-status"), /background: var\(--color-paper-3\); color: var\(--color-muted\)/);
    assert.match(rule(globals, ".sidebar-group:has(> .sidebar-group-label)"), /border-top: var\(--rule-hair\) solid var\(--color-rule-on-ink\)/);
    assert.match(rule(globals, ".sidebar:has(.sidebar-event) .sidebar-nav a"), /min-height: 32px/);
    // Only the event layout's heading changes; OrgHeader's pages keep theirs.
    assert.match(rule(globals, ".main-head h1"), /font-size: 30px/);
    assert.match(rule(globals, ".main-head--event h1"), /font: var\(--display-weight\) var\(--text-3xl\)\/1 var\(--font-display\);[^}]*text-transform: uppercase/);
    assert.match(rule(globals, ".main-crumb.crumbs li + li::before"), /content: "\/"/);
    // OrgHeader still uses the plain breadcrumb line.
    assert.match(rule(globals, ".main-crumb"), /font-size: 12px/);
  });

  it("drops the old overview rules that nothing uses any more", () => {
    for (const gone of [".page-actions", ".status-note", ".checklist-grid", ".pipeline-bar", ".race-track", ".overview-row", ".upload-callout", ".sidebar-event-logo", ".seg-published"]) {
      assert.ok(!globals.includes(`${gone} {`), gone);
    }
    // The skeleton still draws .tiles, and the sales page keeps its own .seg- keys.
    assert.ok(globals.includes(".tiles {"));
    assert.ok(globals.includes(".seg-photo {"));
  });
});

describe("event overview styles from the board", () => {
  it("rules each section on top and pairs the pipeline with Needs attention", () => {
    assert.match(rule(css, ".hm-ov-sec"), /border-top: var\(--rule-bar\) solid var\(--color-ink\)/);
    assert.match(rule(css, ".hm-ov-pair"), /grid-template-columns: minmax\(0, 2fr\) minmax\(0, 1fr\)/);
    assert.match(rule(css, ".hm-ov-stats"), /border-block: var\(--rule-bar\) solid var\(--color-ink\)/);
  });

  it("draws the pipeline in ink tones, failures in the error colour", () => {
    assert.match(rule(css, ".hm-ov-k--published"), /background: var\(--color-ink\)/);
    assert.match(rule(css, ".hm-ov-k--processing"), /background: var\(--color-ink-2\)/);
    assert.match(rule(css, ".hm-ov-k--validating"), /background: var\(--color-slot\)/);
    assert.match(rule(css, ".hm-ov-k--failed"), /background: var\(--color-error\)/);
    assert.match(rule(css, ".hm-ov-attn li.warn"), /border-left-color: var\(--color-error\)/);
  });

  it("ends each course on the checkered finish", () => {
    assert.match(rule(css, ".hm-ov-track li:last-child::after"), /conic-gradient\(var\(--color-paper\) 25%, var\(--color-ink\) 0 50%, var\(--color-paper\) 0 75%, var\(--color-ink\) 0\)/);
    assert.match(rule(css, ".hm-ov-track::before"), /background: var\(--color-ink\)/);
  });

  it("puts a race's only checkpoint on the finish", () => {
    assert.match(rule(css, ".hm-ov-track"), /display: flex; justify-content: flex-end;/);
  });

  it("stacks on phones: one column, the course down the page, no breadcrumb, one row of event links", () => {
    const phone = globals.slice(globals.indexOf("@media (max-width: 860px) {"));
    assert.match(phone, /\.main-crumb\.crumbs \{ display: none; \}/);
    assert.match(phone, /\.main-head--event \{ min-height: 0; \}/);
    assert.match(phone, /\.sidebar:has\(\.sidebar-event\) \.sidebar-nav \{ flex-direction: row; overflow-x: auto;/);
    assert.match(phone, /\.sidebar:has\(\.sidebar-event\) \.sidebar-group-label \{ display: block;/);
    const small = css.slice(css.indexOf("@media (max-width: 860px) {"));
    assert.match(small, /\.hm-ov-race \{ grid-template-columns: minmax\(0, 1fr\);/);
    assert.match(small, /\.hm-ov-track \{ flex-direction: column;/);
    assert.match(small, /\.hm \.hm-ov__plain, \.hm \.hm-ov__btn \{ min-height: 44px; \}/);
    const mid = css.slice(css.indexOf("@media (max-width: 75rem) {"));
    assert.match(mid, /\.hm-ov-pair \{ grid-template-columns: minmax\(0, 1fr\); \}/);
  });

  it("keeps the heading row steady with or without buttons", () => {
    // Wrapped buttons clear the sentence: the row gap covers the 18px they rise.
    assert.match(rule(css, ".hm-ov__head"), /align-items: flex-start;[^}]*gap: calc\(var\(--space-sm\) \+ 18px\) var\(--space-md\);[^}]*margin-top: calc\(var\(--space-xs\) - 22px\)/);
    assert.match(rule(css, ".hm-ov__status"), /line-height: 22px/);
    assert.match(rule(css, ".hm-ov__acts"), /margin-top: calc\(22px - 40px\)/);
    assert.match(rule(css, ".hm-ov__why"), /contain: inline-size/);
    // The page heading these offsets measure from.
    assert.match(rule(globals, ".main-head"), /margin: 0 0 22px/);
  });

  it("shows status messages as the board's tone bars", () => {
    assert.match(rule(css, ".hm-ov .flash"), /border-left: calc\(var\(--rule-bar\) \* 2\) solid var\(--color-success\)/);
    assert.match(rule(css, ".hm-ov .flash.error"), /border-left-color: var\(--color-error\)/);
  });

  it("ships none of the overview boards' sample content", () => {
    // "PKR 923,000" also appears as a format example in a comment in lib/organizer-dashboard.ts, so the
    // figures are checked where they would render: the page itself.
    const samples = /Canal bridge|Mall Road|Lawrence Garden|Promenade turn|Liberty Market|USD 1,240|organizer@example\.invalid/;
    assert.doesNotMatch(page + layout, /PKR 923|3,120|1,380|2,340/);
    for (const path of sources(join(WEB, "src"))) assert.doesNotMatch(readFileSync(path, "utf8"), samples, path);
  });
});
