import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { courseOf, daysUntil, formatKm, journeyStages, photoFunnel, relativeDay } from "../src/lib/event-overview.ts";
import type { Race } from "../src/lib/types.ts";

// P6-019: the event shell (sidebar card, grouped links and the heading), from the approved round
// 15 boards. P6-020: the overview itself, rebuilt from the approved round 16, 16b and 16c boards
// (StaffEventOverview2*) with the owner's 20% fee update of 17 December 2026 (the *-fee copies).
// A visual rebuild: the data, roles, status actions, checklist and wording of the live page stay;
// panels show only figures the page already loads.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8").replace(/\r\n/g, "\n");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const page = read(`${DIR}/page.tsx`);
const layout = read(`${DIR}/layout.tsx`);
const css = read(`${DIR}/overview.css`);
const globals = read("src/app/globals.css");
const system = read("src/app/system.css");
const roles = read("src/lib/roles.ts");
const dialog = read("src/components/ConfirmDialog.tsx");
const eventHead = read("src/components/EventHead.tsx");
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

describe("event overview data and roles (P6-020 keeps P6-008)", () => {
  it("loads the same figures the same way, each one optional", () => {
    assert.match(page, /const \{ client, viewer, org, event \} = await requireEvent\(orgId, eventId\);/);
    assert.match(squash(page), /const \[races, progress, usage, sales, prices, staff, face\] = await Promise\.all\(\[ load\(client\.get<Page<Race>>\(`\$\{api\}\/races`\)\), can\.review \? optional\(client\.get<PipelineProgress>\(`\$\{api\}\/pipeline-progress`\)\) : skip, can\.billing \? optional\(client\.get<Usage>\(`\$\{api\}\/usage`\)\) : skip, can\.billing \? optional\(client\.get<SalesTotals>\(`\$\{api\}\/orders`\)\) : skip, can\.billing && can\.manage \? optional\(client\.get<Page<Price>>\(`\$\{api\}\/pricing`\)\) : skip, can\.staff \? optional\(client\.get<Page<StaffAssignment>>\(`\$\{api\}\/staff`\)\) : skip, can\.manage \? optional\(client\.get<FaceSettings>\(`\$\{api\}\/face-settings`\)\) : skip, \]\);/);
    assert.match(page, /if \(error instanceof ApiError && error\.status === 401\) redirect\("\/auth\/expired"\);/);
    assert.match(page, /unstable_rethrow\(error\);/);
    for (const capability of ["manage", "review", "billing", "staff", "roster", "upload"]) {
      assert.ok(page.includes(`${capability}: roleAllows(org.role, "${capability}"),`), capability);
    }
    assert.match(page, /const transitions = can\.manage \? \(NEXT_STATUS\[event\.status\] \?\? \[\]\) : \[\];/);
    // No new API calls: only the seven reads above. "Tell runners" loads its own (P6-069).
    assert.equal((page.match(/client\.get</g) ?? []).length, 7);
  });

  it("gates each panel by the role that loads its figures", () => {
    assert.match(page, /const fee = can\.billing \? \(/);
    assert.match(page, /const photos = can\.review \? \(/);
    assert.match(page, /const salesPanel = can\.billing \? \(/);
    assert.match(squash(page), /<h2 id="team-title">Team and privacy<\/h2> \{href\("staff"\) \? <Link className="hm-link" href=\{href\("staff"\) as string\}>Event team<\/Link> : null\} <\/div> \{can\.staff \? \(/);
    assert.match(page, /\{face \? \(\s*<div>\s*<dt>Face search<\/dt>/);
    assert.match(page, /\{single \? <div><dt>Each photo<\/dt>/);
    assert.match(page, /const raceDayAhead = event\.startsAt !== null && daysUntil\(event\.startsAt, event\.timezoneName, now\) > 0;/);
    assert.match(page, /\{totals\.length === 0 \? "nothing is sold" : "nothing is sold now"\}/);
  });

  it("links only to pages this role has in its sidebar", () => {
    assert.match(page, /const pages = eventPages\(org\.role, base\);/);
    assert.match(page, /const href = \(path: string\) => \(pages\.has\(`\$\{base\}\/\$\{path\}`\) \? `\$\{base\}\/\$\{path\}` : null\);/);
    for (const path of ["pricing", "photos", "upload", "sales", "coupons", "staff", "review", "details", "face-search"]) {
      assert.ok(page.includes(`href("${path}")`), path);
    }
  });

  it("draws its own event head: breadcrumb, cover, name and the four facts", () => {
    assert.match(squash(page), /<ol className="hm-ov-crumbs"> <li>\{org\.name\}<\/li> <li><Link href=\{orgBase\} prefetch=\{false\}>\{eventsLabel\}<LinkPending \/><\/Link><\/li> <li aria-current="page">\{event\.name\}<\/li>/);
    assert.match(page, /<img src=\{`\$\{base\}\/branding\/cover`\} alt="" decoding="async" fetchPriority="high" \/>/);
    assert.match(page, /<span className="hm-ov-head__cover hm-ov-head__cover--none">No cover yet<\/span>/);
    assert.match(page, /<h1>\{event\.name\}<\/h1>/);
    for (const label of ['label: "Race day"', 'label: "Place"', 'label: "Gallery"', 'label: "Status"']) assert.ok(page.includes(label), label);
    assert.match(page, /`\$\{formatDateTime\(event\.startsAt, event\.timezoneName\)\} \(\$\{event\.timezoneName\}\)` : "Date not set"/);
    assert.match(page, /`Live since \$\{formatDate\(event\.publishedAt, event\.timezoneName\)\}`/);
    assert.match(page, /event\.status === "draft" \? "Private draft"/);
    assert.match(page, /value: galleryModeLabel\(event\.galleryMode\)/);
    // The layout leaves its own heading out on the overview only.
    assert.match(squash(layout), /<EventHead overviewHref=\{`\$\{orgBase\}\/events\/\$\{event\.id\}`\}> <div className="main-head main-head--event">/);
    assert.match(eventHead, /const pathname = \(usePathname\(\) \?\? ""\)\.toLowerCase\(\)\.replace\(\/\\\/\$\/, ""\);/);
    assert.match(eventHead, /if \(pathname === overviewHref\.toLowerCase\(\)\) return null;/);
  });

  it("keeps the status actions, and confirms Unpublish and Archive in a box on the page (round 16c)", () => {
    for (const text of [
      'draft: [{ status: "published", label: "Publish event" }]',
      'confirm: { title: "Unpublish this event?", body: "It will disappear from the public event directory until you publish it again." }',
      'confirm: { title: "Archive this event?", body: "It will be removed from the public event directory." }',
      '"This event is a private draft. Publishing opens its page to anyone who has the link. fotosho checks your first event before it shows on the home page. A start time is required first."',
      '"This event is archived and no longer listed publicly."',
    ]) assert.ok(page.includes(text), text);
    assert.match(squash(page), /<form key=\{t\.status\} action=\{changeEventStatus\}> \{ids\} <input type="hidden" name="status" value=\{t\.status\} \/>/);
    assert.match(page, /<input type="hidden" name="organizationId" value=\{org\.id\} \/>/);
    assert.match(page, /<input type="hidden" name="eventId" value=\{event\.id\} \/>/);
    assert.match(page, /<ConfirmDialog label=\{t\.label\} title=\{t\.confirm\.title\} body=\{t\.confirm\.body\} className="hm-ov-plain" \/>/);
    assert.match(page, /\{event\.status === "published" \? \(\s*<Link className="hm-btn hm-btn--secondary hm-btn--small hm-ov-btn" href=\{`\/events\/\$\{event\.id\}`\}>/);
    assert.match(squash(page), /View runner page<span className="visually-hidden">, opens the public event page<\/span>/);
    assert.match(page, /<Flash params=\{await searchParams\} \/>/);
    // The box: both submit buttons wait for the script (P6-066); Cancel closes; the second button submits.
    assert.match(squash(dialog), /<button type="submit" disabled=\{!ready\} className=\{className\} aria-haspopup="dialog" role=\{switchOn === undefined \? undefined : "switch"\} aria-checked=\{switchOn\} onClick=\{\(event\) => \{ const dialog = ref\.current; if \(dialog && typeof dialog\.showModal === "function"\) \{ event\.preventDefault\(\); dialog\.showModal\(\); \} \}\} >/);
    assert.match(dialog, /<dialog ref=\{ref\} className="hm-confirm" aria-labelledby=\{`\$\{id\}-title`\} aria-describedby=\{`\$\{id\}-body`\}>/);
    assert.match(squash(dialog), /<button type="button" className="hm-confirm__cancel" onClick=\{\(\) => ref\.current\?\.close\(\)\}> Cancel <\/button> \{\/\* Closing first[^}]*\*\/\} <button type="submit" disabled=\{!ready\} className="hm-btn hm-btn--secondary hm-btn--small" onClick=\{\(\) => ref\.current\?\.close\(\)\}> \{confirmLabel \?\? label\} <\/button>/);
    assert.doesNotMatch(page, /window\.confirm|ConfirmButton/);
  });

  it("blocks Publish without a start date and says why on the page", () => {
    assert.match(page, /const needsDate = \(t: Transition\) => t\.status === "published" && !event\.startsAt;/);
    assert.match(page, /disabled=\{needsDate\(t\)\}/);
    assert.match(page, /title=\{event\.startsAt \? undefined : "Set a start date first"\}/);
    assert.match(page, /aria-describedby=\{needsDate\(t\) \? "publish-why" : undefined\}/);
    assert.match(squash(page), /\{transitions\.some\(needsDate\) \? \( <p className="hm-ov-acts__why" id="publish-why"> Set a start date first\. <Link className="hm-link" href=\{`\$\{base\}\/details`\}>Add it in Details<\/Link> <\/p>/);
  });

  it("keeps the setup checklist for managers, shown as a grid for a draft (round 16b)", () => {
    assert.match(page, /const steps = can\.manage\s*\? setupChecklist\(\{/);
    assert.match(page, /rosterHasRunners: can\.roster && usage \? usage\.registeredParticipantCount > 0 : null,/);
    assert.match(squash(page), /checkpoints: activeRaces\.reduce\( \(sum, race\) => sum \+ race\.checkpoints\.filter\(\(cp\) => cp\.status === "active"\)\.length, 0, \),/);
    assert.match(squash(page), /\? staff\.items\.filter\(\(a\) => a\.eventRole === "photographer" && a\.status === "active"\)\.length : null;/);
    assert.match(page, /const settingUp = event\.status === "draft" && steps\.length > 0;/);
    assert.match(page, /\{settingUp \? \(\s*<section className="hm-ov-panel" aria-labelledby="checklist-title">/);
    // The checklist stands in for Needs you and the small panels while a draft is set up.
    assert.match(page, /const small = settingUp \? \[\] : \[salesPanel, team, runnerPage\]\.filter\(Boolean\);/);
    assert.match(squash(page), /<h2 id="checklist-title">Get ready for race day<\/h2> <p className="hm-ov-quiet">\{done\} of \{steps\.length\} done\. \{DRAFT_NOTE\}<\/p>/);
    assert.match(page, /role="img" aria-label=\{`\$\{done\} of \$\{steps\.length\} steps done`\}>/);
    assert.match(page, /\{steps\.map\(\(step, index\) => <span key=\{step\.key\} className=\{index < done \? "on" : undefined\} \/>\)\}/);
    assert.match(page, /<strong>\{step\.title\}\{step\.done \? <span className="visually-hidden"> \(done\)<\/span> : null\}<\/strong>/);
    assert.match(page, /<Link className="hm-link" href=\{`\$\{base\}\/\$\{step\.path\}`\}>\{step\.action\}<span className="visually-hidden">: \{step\.title\}<\/span><\/Link>/);
    assert.match(page, /<span className="hm-ov-todo__mark" aria-hidden="true">\{step\.done \? <Tick \/> : index \+ 1\}<\/span>/);
  });

  it("draws the journey with each stage's state for screen readers", () => {
    assert.match(page, /steps: steps\.length > 0 \? \{ done, total: steps\.length \} : null,/);
    assert.match(page, /<span className="visually-hidden">, \{stage\.state === "done" \? "Done" : stage\.state === "now" \? "Now" : "Next"\}<\/span>/);
    assert.match(page, /\{stage\.state === "now" \? <span className="hm-ov-jnow" aria-hidden="true">Now<\/span> : null\}/);
    assert.match(page, /\{event\.status === "archived" \? <p className="hm-ov-quiet hm-ov-journey__note">\{ARCHIVED_NOTE\}<\/p> : null\}/);
  });

  it("lists what needs you, or says nothing does; no plan allowance card any more", () => {
    assert.match(page, /const failed = progress\?\.processingFailedCount \?\? 0;/);
    for (const text of [
      'text: `${plural(failed, "photo", "photos")} failed processing`, href: href("photos"), action: "Open photo library"',
      'n: "Off", text: "Face search: runners can only find photos by bib", href: href("face-search"), action: "Record the attestation"',
      '<p className="hm-ov-clear">Nothing needs you right now.</p>',
    ]) assert.ok(page.includes(text), text);
    assert.doesNotMatch(page, /left on your plan|allowanceWarning|feeContract|includedPhotosRemaining/);
    assert.match(page, /const showNeeds = !settingUp && \(can\.review \|\| can\.manage\);/);
  });

  it("shows the photos funnel, or 'No photos yet' when nothing was ever uploaded", () => {
    // Photos processed but not yet published, or still uploading, never read as "No photos yet".
    assert.match(squash(page), /const noPhotos = progress !== null && progress\.uploadAttemptCount <= 0 && progress\.uploadedCount <= 0 && progress\.acceptedPhotoCount <= 0 && progress\.publishedCount <= 0 && progress\.processingCount <= 0 && progress\.validationPendingCount <= 0 && progress\.failedCount <= 0 && progress\.duplicateCount <= 0 && progress\.rejectedCount <= 0;/);
    assert.match(page, /<strong>No photos yet<\/strong>/);
    assert.match(page, /"Photographers upload from Upload once the event has them assigned\."/);
    assert.match(page, /<span>of uploaded photos are live for runners<\/span>/);
    assert.match(page, /<ol className="hm-ov-funnel" aria-label="Photos from upload to published">/);
    assert.match(page, /<p className="hm-ov-quiet">Updates when you reload\.<\/p>/);
  });

  it("shows fotosho's fee as the rule and the real net sales, never a worked-out fee (17 December 2026)", () => {
    assert.match(page, /<h2 id="fee-title">Fotosho’s fee<\/h2>/);
    assert.match(page, />Prices<\/Link>/);
    assert.match(page, /const sells = event\.galleryMode === "paid";/);
    for (const text of [
      "<strong>No fee</strong>",
      "How Free and Prepaid galleries are charged is still to be decided.",
      "<strong>20%</strong>",
      '"of each sale, once runners buy" : "of each sale"',
      "Nothing to pay before runners buy.",
      '" No charge for uploads, photos or runners."',
      "<div><dt>Coupons</dt><dd>Fee on the price paid</dd></div>",
      "<div><dt>Refunds</dt><dd>Return their fee</dd></div>",
    ]) assert.ok(page.includes(text), text);
    // Fee rounding is still open: nothing multiplies or divides money for the fee.
    assert.doesNotMatch(page, /\* 0\.8|\* 0\.2|\/ 5n|\* 20n|80n|yours after/i);
    assert.match(roles, /\["billing", "pricing", "Prices"\]/);
  });

  it("shows sales one line per currency, never added together, and 'Not loaded' for a failed figure", () => {
    assert.match(page, /\{totals\.length === 0 \? "None yet" : formatMoneyShort\(totals\[0\]!\.netMinor, totals\[0\]!\.currency\)\}/);
    assert.match(page, /<div key=\{total\.currency\}><dt>Net sales, \{total\.currency\}<\/dt><dd>\{formatMoneyShort\(total\.netMinor, total\.currency\)\}<\/dd><\/div>/);
    assert.match(squash(page), /<div className="hm-ov-lead hm-ov-lead--text"><strong>Not loaded<\/strong><span>Reload to try again<\/span><\/div>/);
    for (const text of ["<dt>Each photo</dt>", "<dt>All of a runner’s photos</dt>", "<dt>Gallery</dt>", "<dt>Coupons</dt>"]) assert.ok(page.includes(text), text);
  });

  it("shows the team and privacy panel to staff who manage or review, the runner page to all but upload-only staff", () => {
    assert.match(page, /const uploadOnly = can\.upload && !can\.review;/);
    assert.match(page, /const team = can\.staff \|\| can\.review \|\| can\.manage \? \(/);
    assert.match(page, /const runnerPage = !uploadOnly \? \(/);
    for (const text of ["<dt>Photo review</dt>", "<dt>Face search</dt>", "<dt>Selfies deleted</dt><dd>Within 24 hours</dd>", "<dt>Cover photo</dt>", "<dt>Logo</dt>", "<dt>Brand colour</dt>", "What runners see on the event page."]) {
      assert.ok(page.includes(text), text);
    }
    assert.match(page, /\{uploadOnly \? \(/);
    assert.match(page, /href=\{`\$\{base\}\/upload`\}>Open upload<\/Link>/);
    assert.ok(page.includes("Add your photos for this event. They are checked and processed before anyone sees them."));
  });

  it("draws each race as its course, with the live wording for empty races", () => {
    assert.match(page, /const activeRaces = races\.items\.filter\(\(race\) => race\.status === "active"\);/);
    assert.match(page, /const course = courseOf\(race\);/);
    assert.match(page, /aria-label=\{`Checkpoints along the \$\{course\.name\} course`\}/);
    assert.match(page, /<p className="hm-ov-course__none">Spaced evenly until distances are set\.<\/p>/);
    assert.match(squash(page), /No checkpoints yet\.\{can\.manage \?/);
    assert.match(squash(page), /No races yet\.\{can\.manage \? <> <Link className="hm-link" href=\{`\$\{base\}\/races`\}>Add the first race<\/Link>\.<\/> : null\}/);
    assert.match(page, /\{can\.manage \? <Link className="hm-link" href=\{`\$\{base\}\/races`\}>Edit races<\/Link> : null\}/);
  });
});

describe("event overview helpers (P6-020)", () => {
  const fmt = (iso: string) => iso.slice(0, 10);
  const now = new Date("2026-12-16T10:00:00Z");
  const base = { publishedAt: "2026-12-01T00:00:00Z", timezoneName: "Asia/Karachi", now, formatDate: fmt };

  it("formats distances and days", () => {
    assert.equal(formatKm(21097), "21.1 km");
    assert.equal(formatKm(10000), "10 km");
    assert.equal(formatKm(0), "0 km");
    assert.equal(formatKm(2500), "2.5 km");
    assert.equal(relativeDay(0), "today");
    assert.equal(relativeDay(1), "tomorrow");
    assert.equal(relativeDay(-1), "yesterday");
    assert.equal(relativeDay(16), "in 16 days");
    assert.equal(relativeDay(-3), "3 days ago");
    // Calendar days in the event's timezone: 23:30 UTC on the 16th is already the 17th in Karachi.
    assert.equal(daysUntil("2026-12-16T23:30:00Z", "Asia/Karachi", now), 1);
    assert.equal(daysUntil("2026-12-13T01:00:00Z", "Asia/Karachi", now), -3);
  });

  it("walks a draft, a live event before and after race day, and an archived event", () => {
    const draft = journeyStages({ ...base, status: "draft", startsAt: "2027-01-01T02:00:00Z", publishedAt: null, steps: { done: 3, total: 6 } });
    assert.deepEqual(draft.map((s) => s.state), ["now", "next", "next", "next", "next"]);
    assert.equal(draft[0]!.line, "3 of 6 steps done");
    assert.equal(draft[0]!.fill, 50);
    assert.equal(draft[1]!.line, "Not yet");
    assert.equal(draft[2]!.line, "2027-01-01, in 16 days");
    assert.equal(draft[3]!.line, "After race day");
    assert.equal(draft[4]!.sub, "Event face data is deleted then, or after 90 days");

    const before = journeyStages({ ...base, status: "published", startsAt: "2026-12-20T02:00:00Z", steps: { done: 6, total: 6 } });
    assert.deepEqual(before.map((s) => s.state), ["done", "done", "now", "next", "next"]);
    assert.equal(before[0]!.line, "All 6 steps done");
    assert.equal(before[0]!.fill, undefined);

    const after = journeyStages({ ...base, status: "published", startsAt: "2026-12-13T01:00:00Z", steps: null });
    assert.deepEqual(after.map((s) => s.state), ["done", "done", "done", "now", "next"]);
    assert.equal(after[0]!.line, "Done");
    assert.equal(after[1]!.line, "2026-12-01");
    assert.equal(after[2]!.line, "2026-12-13, 3 days ago");
    assert.equal(after[3]!.line, "Gallery open");

    const archived = journeyStages({ ...base, status: "archived", startsAt: "2026-11-01T01:00:00Z", steps: null });
    assert.deepEqual(archived.map((s) => s.state), ["done", "done", "done", "done", "done"]);
    assert.deepEqual(archived.map((s) => s.line), ["Done", "2026-12-01", "2026-11-01", "Ended", "Closed"]);
    assert.equal(archived[4]!.sub, undefined);

    // Race day itself is the current stage, not yet passed.
    const today = journeyStages({ ...base, status: "published", startsAt: "2026-12-16T02:00:00Z", steps: null });
    assert.deepEqual(today.map((s) => s.state), ["done", "done", "now", "next", "next"]);
    assert.equal(today[2]!.line, "2026-12-16, today");
    const odd = journeyStages({ ...base, status: "cancelled", startsAt: null, steps: null });
    assert.deepEqual(odd.map((s) => s.state), ["done", "next", "next", "next", "next"]);

    const undated = journeyStages({ ...base, status: "published", startsAt: null, steps: null });
    assert.equal(undated[2]!.line, "Date not set");
    assert.equal(undated[2]!.state, "next");
    assert.equal(undated[3]!.state, "now");
  });

  const race = (distanceM: number | null, cps: [string, number | null][]): Race => ({
    id: "r1", code: "R", name: "Race", distanceM, sortOrder: 1, status: "active",
    checkpoints: cps.map(([name, d], i) => ({ id: `c${i}`, raceId: "r1", name, distanceM: d, sortOrder: i, status: "active" })),
  });

  it("draws a course to scale, evenly when a distance is missing, and one checkpoint at the start", () => {
    const scaled = courseOf(race(10000, [["A", 0], ["B", 2500], ["C", 10000]]));
    assert.equal(scaled.even, false);
    assert.deepEqual(scaled.marks.map((m) => m.at), [0, 25, 100]);
    assert.deepEqual(scaled.marks.map((m) => m.km), ["0 km", "2.5 km", "10 km"]);
    assert.equal(scaled.summary, "10 km, 3 checkpoints");
    const even = courseOf(race(null, [["A", null], ["B", 500], ["C", null]]));
    assert.equal(even.even, true);
    assert.deepEqual(even.marks.map((m) => m.at), [0, 50, 100]);
    assert.deepEqual(even.marks.map((m) => m.km), [null, null, null]);
    assert.equal(even.summary, "Distance not set, 3 checkpoints");
    assert.deepEqual(courseOf(race(5000, [["Only", null]])).marks.map((m) => m.at), [0]);
    assert.equal(courseOf(race(null, [])).summary, "Distance not set");
    assert.equal(courseOf(race(5000, [["Start", 0]])).summary, "5 km, 1 checkpoint");
    // Archived checkpoints are left off; the course follows the stored order when spaced evenly...
    const mixed = race(null, [["A", null], ["B", null], ["C", null]]);
    mixed.checkpoints[1]!.status = "archived";
    mixed.checkpoints[0]!.sortOrder = 9;
    assert.deepEqual(courseOf(mixed).marks.map((m) => m.name), ["C", "A"]);
    // ...and distance order when drawn to scale, whatever the stored order says.
    const unsorted = race(10000, [["Far", 8000], ["Near", 2000], ["Start", 0]]);
    assert.deepEqual(courseOf(unsorted).marks.map((m) => [m.name, m.at]), [["Start", 0], ["Near", 20], ["Far", 80]]);
    // A checkpoint past the race's own distance never draws off the line.
    assert.deepEqual(courseOf(race(5000, [["A", 0], ["B", 6000]])).marks.map((m) => m.at), [0, 100]);
  });

  it("builds the photos funnel against the widest row", () => {
    const { rows, livePercent } = photoFunnel({
      uploadedCount: 200, uploadingCount: 0, abandonedCount: 3, acceptedPhotoCount: 150, validationPendingCount: 10,
      duplicateCount: 4, rejectedCount: 2, validationFailedCount: 1, processingCount: 20, processingFailedCount: 5, publishedCount: 100,
    });
    assert.equal(livePercent, 50);
    assert.deepEqual(rows.map((r) => r.width), [100, 75, 50]);
    assert.equal(rows[0]!.note, "None still uploading. 3 uploads abandoned");
    assert.equal(rows[1]!.note, "10 still being checked. 7 set aside: 4 duplicates, 2 rejected, 1 failed check");
    assert.equal(rows[2]!.note, "20 processing now.");
    assert.equal(rows[2]!.alert, "5 failed processing");
    // The widest row sets the scale, even when more passed checks than are counted as uploaded.
    const odd = photoFunnel({
      uploadedCount: 50, uploadingCount: 0, abandonedCount: 1, acceptedPhotoCount: 100, validationPendingCount: 0,
      duplicateCount: 1, rejectedCount: 0, validationFailedCount: 1, processingCount: 0, processingFailedCount: 0, publishedCount: 25,
    });
    assert.deepEqual(odd.rows.map((r) => r.width), [50, 100, 25]);
    assert.equal(odd.livePercent, 25);
    assert.equal(odd.rows[0]!.note, "None still uploading. 1 upload abandoned");
    assert.equal(odd.rows[1]!.note, "None still being checked. 2 set aside: 1 duplicate, 0 rejected, 1 failed check");
    assert.equal(odd.rows[2]!.note, "None processing now.");
    const none = photoFunnel({
      uploadedCount: 0, uploadingCount: 2, abandonedCount: 0, acceptedPhotoCount: 0, validationPendingCount: 0,
      duplicateCount: 0, rejectedCount: 0, validationFailedCount: 0, processingCount: 0, processingFailedCount: 0, publishedCount: 0,
    });
    assert.equal(none.livePercent, 0);
    assert.equal(none.rows[0]!.note, "2 still uploading");
    assert.equal(none.rows[2]!.alert, undefined);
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
    assert.match(layout, /const eventsLabel = org\.role === "photographer" \? "Your events" : "Events";/);
    assert.match(layout, /<PageTitle items=\{groups\.flatMap\(\(group\) => group\.items\)\} fallback=\{event\.name\} \/>/);
  });

  it("styles the card, the grouped links and the heading from the board", () => {
    assert.match(rule(globals, ".sidebar-event.status-draft .sidebar-event-status"), /border-color: var\(--color-on-ink\); color: var\(--color-on-ink\)/);
    assert.match(rule(globals, ".sidebar-event.status-archived .sidebar-event-status"), /background: var\(--color-paper-3\); color: var\(--color-muted\)/);
    assert.match(rule(globals, ".sidebar-group:has(> .sidebar-group-label)"), /border-top: var\(--rule-hair\) solid var\(--color-rule-on-ink\)/);
    assert.match(rule(globals, ".sidebar:has(.sidebar-event) .sidebar-nav a"), /min-height: 32px/);
    // Only the event layout's heading changes; OrgHeader's pages keep theirs.
    assert.match(rule(globals, ".main-head h1"), /font-size: 30px/);
    assert.match(rule(globals, ".main-head--event h1"), /font: var\(--display-weight\) var\(--text-3xl\)\/1 var\(--font-display\);/);
    // Dashboard redesign (22 Dec 2026): sentence-case headings in the body face inside the staff shell.
    assert.doesNotMatch(rule(globals, ".main-head--event h1"), /uppercase/);
    // Main's heading face (Saira Condensed) stays; only the capitals go.
    assert.doesNotMatch(rule(globals, ".app-shell"), /--font-display/);
    assert.match(globals, /\.app-shell :where\(\.hm\) :is\(h1, h2, h3\) \{ text-transform: none; \}/);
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

describe("event overview styles from the board (round 16)", () => {
  it("lays out the head as cover, name and actions", () => {
    assert.match(rule(css, ".hm-ov-head"), /grid-template-columns: 136px minmax\(0, 1fr\) auto/);
    assert.match(rule(css, ".hm-ov-head__cover"), /width: 136px; height: 96px/);
    assert.doesNotMatch(rule(css, ".hm .hm-ov-head h1"), /uppercase/);
  });

  it("draws the journey: done stages in ink, the current one in the accent, the finish checkered", () => {
    assert.match(rule(css, ".hm-ov-journey"), /grid-template-columns: repeat\(5, minmax\(0, 1fr\)\)/);
    assert.match(rule(css, ".hm-ov-journey > .is-done > .hm-ov-jmark"), /background: var\(--color-ink\)/);
    assert.match(rule(css, ".hm-ov-journey > .is-now > .hm-ov-jmark"), /background: var\(--color-accent\)/);
    assert.match(rule(css, ".hm-ov-journey > li.is-now::before"), /var\(--fill, 0%\)/);
    assert.match(rule(css, ".hm-ov-journey > li > .hm-ov-jmark.hm-ov-jmark--finish"), /conic-gradient/);
  });

  it("boxes each panel and pairs photos with the fee", () => {
    assert.match(rule(css, ".hm-ov-panel"), /border: var\(--rule-hair\) solid var\(--color-rule\)/);
    assert.match(rule(css, ".hm-ov-grid--a"), /grid-template-columns: minmax\(0, 2fr\) minmax\(0, 1fr\)/);
    assert.match(rule(css, ".hm-ov-grid--b"), /grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
    assert.match(rule(css, ".hm-ov-grid--b.hm-ov-grid--2"), /repeat\(2, minmax\(0, 1fr\)\)/);
  });

  it("marks failures in the error colour", () => {
    assert.match(rule(css, ".hm-ov-need--bad"), /border-left-color: var\(--color-error\)/);
    assert.match(rule(css, ".hm-ov-funnel__note b"), /color: var\(--color-error\)/);
    assert.match(rule(css, ".hm-ov-clear"), /solid var\(--color-success\)/);
  });

  it("draws courses to scale, ending on the checkered finish; one checkpoint reads from the start", () => {
    assert.match(rule(css, ".hm-ov-scale li"), /left: var\(--at\)/);
    assert.match(rule(css, ".hm-ov-scale::after"), /conic-gradient\(var\(--color-paper\) 25%, var\(--color-ink\) 0 50%, var\(--color-paper\) 0 75%, var\(--color-ink\) 0\)/);
    assert.match(rule(css, ".hm-ov-scale.hm-ov-scale--one li > span"), /left: 0; right: auto; text-align: left/);
  });

  it("stacks on narrow screens: one column, the journey and courses down the page, no breadcrumb", () => {
    const phone = css.slice(css.indexOf("@media (max-width: 60rem) {"));
    assert.match(phone, /\.hm-ov-crumbs \{ display: none; \}/);
    assert.match(phone, /\.hm-ov-journey \{ grid-template-columns: minmax\(0, 1fr\);/);
    assert.match(phone, /\.hm-ov-course \{ grid-template-columns: minmax\(0, 1fr\);/);
    assert.match(phone, /\.hm-ov-scale \{ height: auto; margin: 0; display: flex; flex-direction: column;/);
    assert.match(phone, /\.hm \.hm-ov-plain, \.hm \.hm-ov-btn \{ min-height: 44px; \}/);
    const mid = css.slice(css.indexOf("@media (max-width: 75rem) {"));
    assert.match(mid, /\.hm-ov-grid--a \{ grid-template-columns: minmax\(0, 1fr\); \}/);
    assert.match(mid, /\.hm-ov-needs ul \{ grid-template-columns: minmax\(0, 1fr\); \}/);
    // The event layout's phone rules stay.
    const shell = globals.slice(globals.indexOf("@media (max-width: 860px) {"));
    assert.match(shell, /\.sidebar:has\(\.sidebar-event\) \.sidebar-nav \{ flex-direction: row; overflow-x: auto;/);
  });

  it("styles the confirmation box from the board", () => {
    assert.match(rule(system, ".hm-confirm"), /border: var\(--rule-hair\) solid var\(--color-ink\)/);
    assert.match(rule(system, ".hm-confirm h2"), /text-transform: uppercase/);
    assert.match(rule(system, ".hm-confirm__acts"), /justify-content: flex-end/);
  });

  it("shows status messages as the board's tone bars", () => {
    assert.match(rule(css, ".hm-ov .flash"), /border-left: calc\(var\(--rule-bar\) \* 2\) solid var\(--color-success\)/);
    assert.match(rule(css, ".hm-ov .flash.error"), /border-left-color: var\(--color-error\)/);
  });

  it("drops the round 15 overview rules and the plan meters", () => {
    for (const gone of [".hm-ov-sec {", ".hm-ov-pair {", ".hm-ov-stats {", ".hm-ov-lane {", ".hm-ov-track {", ".hm-ov__head {", ".hm-ov-meter {"]) assert.ok(!css.includes(gone), gone);
  });

  it("never ships the boards' New tags or sample content", () => {
    assert.doesNotMatch(page, /tag--new|>New</);
    // "PKR 923,000" also appears as a format example in a comment in lib/organizer-dashboard.ts, so the
    // figures are checked where they would render: the page itself.
    const samples = /Canal bridge|Mall Road|Lawrence Garden|Promenade turn|Liberty Market|Lakeside Promenade|City Half Marathon|New Year 5K|USD 1,240|organizer@example\.invalid/;
    assert.doesNotMatch(page + layout, /PKR 923|PKR 738|PKR 184|3,120|1,380|2,340|4,986|4,512/);
    for (const path of sources(join(WEB, "src"))) assert.doesNotMatch(readFileSync(path, "utf8"), samples, path);
  });
});
