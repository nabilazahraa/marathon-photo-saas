import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import {
  approveLabel, checks, explain, kindLabel, pickApproval, reasonsFor, reviewNotices, sentAgo, waitingParts,
  type Approval, type EventReview, type ReviewPart,
} from "../src/lib/approvals.ts";

const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const base: Approval = {
  eventId: "13000000-0000-4000-8000-000000000001", organizationId: "10000000-0000-4000-8000-000000000001",
  organizationName: "Synthetic Sports", name: "Synthetic City 10K", startsAt: null, timezoneName: "Asia/Karachi",
  locationLabel: null, listingVersion: null, logoVersion: null, coverVersion: null, currentLogoVersion: null,
  currentCoverVersion: null, submittedAt: null, earlierEvents: 0, ownerEmail: null,
};

describe("P6-067 approvals: what the admin reads", () => {
  it("names exactly the parts that wait", () => {
    const first = { ...base, listingVersion: "a", coverVersion: "b" };
    assert.deepEqual(waitingParts(first), [{ part: "event", version: "a" }, { part: "cover", version: "b" }]);
    assert.equal(kindLabel(first), "First event, with a banner");
    assert.equal(approveLabel(first), "Approve event and banner");
    assert.match(explain(first), /home page, with its banner\.$/);
    assert.equal(kindLabel({ ...base, listingVersion: "a" }), "First event, no banner or logo");
    const images = { ...base, coverVersion: "b", logoVersion: "c" };
    assert.equal(kindLabel(images), "New banner and logo");
    assert.match(explain(images), /Until you approve, runners don’t see the banner and logo\.$/);
    assert.match(explain({ ...images, currentCoverVersion: "x" }), /Until you approve, the old banner stays up and runners don’t see the new logo\.$/);
    assert.match(explain({ ...images, currentCoverVersion: "x", currentLogoVersion: "y" }), /the old banner and logo stay up\.$/);
    assert.match(explain({ ...first, earlierEvents: 1 }), /^Synthetic Sports has no event on the home page\. Its link/);
    assert.equal(checks({ ...base, listingVersion: "a" }).length, 3);
    assert.equal(checks(first).length, 6);
  });
  it("offers only reasons the API takes for that part", () => {
    assert.deepEqual(reasonsFor("event").map(([code]) => code), ["test_event", "wrong_details", "not_their_race", "unsuitable"]);
    assert.deepEqual(reasonsFor("cover").map(([code]) => code), ["unsuitable", "other_brand", "not_this_race", "quality"]);
    assert.deepEqual(reasonsFor("logo"), reasonsFor("cover"));
  });
  it("says how long something has waited and picks the oldest by default", () => {
    const now = new Date("2027-01-01T12:00:00Z");
    assert.equal(sentAgo("2027-01-01T11:59:40Z", now), "Sent just now");
    assert.equal(sentAgo("2027-01-01T11:40:00Z", now), "Sent 20 minutes ago");
    assert.equal(sentAgo("2027-01-01T11:00:00Z", now), "Sent 1 hour ago");
    assert.equal(sentAgo("2026-12-29T12:00:00Z", now), "Sent 3 days ago");
    const other = { ...base, eventId: "13000000-0000-4000-8000-000000000002" };
    assert.equal(pickApproval([base, other], other.eventId), other);
    assert.equal(pickApproval([base, other], "unknown"), base);
    assert.equal(pickApproval([], null), null);
  });
});

describe("P6-067 approvals: what the organizer is told", () => {
  const part = (status: ReviewPart["status"]): ReviewPart => ({ status, reason: null, note: null, earlierPublic: false });
  const review = (listing: ReviewPart["status"], cover: ReviewPart["status"], hidden = false): EventReview =>
    ({ listing: part(listing), cover: part(cover), logo: part("none"), hidden });
  it("shows waiting parts once published and refused parts always", () => {
    const told = (status: string, value: EventReview | null) => reviewNotices({ status, review: value }).map((n) => [n.part, n.state]);
    assert.deepEqual(told("published", review("pending", "pending")), [["event", "waiting"], ["cover", "waiting"]]);
    assert.deepEqual(told("draft", review("none", "pending")), []);
    assert.deepEqual(told("draft", review("rejected", "rejected")), [["event", "refused"], ["cover", "refused"]]);
    // A refused event holds its images back, so nothing says they are being checked.
    assert.deepEqual(told("published", review("rejected", "pending")), [["event", "refused"]]);
    assert.deepEqual(told("published", review("approved", "approved")), []);
    assert.deepEqual(told("published", review("pending", "rejected", true)), []); // the hidden notice alone
    assert.deepEqual(told("published", null), []);
  });
  it("says so when the owner could not be emailed, and sends a line break as one character", () => {
    const actions = read("src/app/dashboard/admin/approvals/actions.ts");
    for (const code of ["approval_approved_no_email", "approval_rejected_no_email"]) {
      assert.match(actions, new RegExp(`ownerEmailed \\? "[a-z_]+" : "${code}"`));
      assert.match(read("src/lib/notices.ts"), new RegExp(`${code}: ".*could not be sent`));
    }
    assert.match(actions, /const note = .*replace\(\/\\r\\n\?\/g, "\\n"\)\.trim\(\)/);
    assert.doesNotMatch(read("src/components/ReviewNotices.tsx"), /email you/);
    assert.match(read("src/components/ReviewNotices.tsx"), /notice\.part !== "event" \|\| notice\.state === "refused"/);
  });
  it("no longer promises that a saved image shows at once", () => {
    const dir = "src/app/dashboard/o/[orgId]/events/[eventId]";
    assert.doesNotMatch(read(`${dir}/details/branding/BrandingWorkspace.tsx`), /as soon as you/);
    assert.match(read(`${dir}/details/branding/page.tsx`), /<ReviewNotices event=\{event\} only="images" \/>/);
    assert.match(read(`${dir}/page.tsx`), /can\.manage \? <ReviewNotices event=\{event\} \/>/);
  });
});

describe("P6-067 the Approvals page", () => {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "./tests/support/admin-render.mjs"], {
    cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8", timeout: 60000,
  });
  assert.equal(result.status, 0, result.stderr);
  const { html, denied } = JSON.parse(result.stdout) as { html: Record<string, string>; denied: string[] };
  const page = (name: string) => html[name] ?? "";
  it("reviews the oldest, with one lime button and every waiting version in both forms", () => {
    assert.match(page("approvals"), /<h2 id="hm-ap-r">Synthetic City 10K<\/h2>/);
    assert.equal(page("approvals").match(/hm-btn--primary/g)?.length, 1);
    assert.match(page("approvals"), />Approve event and banner</);
    for (const version of ["b".repeat(32), "c".repeat(16)]) {
      assert.equal(page("approvals").split(`value="${version}"`).length - 1, 2);
    }
    assert.match(page("approvals"), /value="event:test_event"/);
    assert.match(page("approvals"), /value="cover:quality"/);
    assert.doesNotMatch(page("approvals"), /value="logo:/);
  });
  it("shows the picture on the site beside a new one, or the initials", () => {
    assert.match(page("approvalsImage"), /Synthetic Harbour Half<\/h2>/);
    assert.match(page("approvalsImage"), /images\/cover\?current=1&amp;v=f{16}/);
    assert.doesNotMatch(page("approvalsImage"), /images\/logo\?current=1/);
    assert.match(page("approvalsImage"), /No active owner/);
  });
  it("has an empty state and refuses non-admins", () => {
    assert.match(page("emptyApprovals"), /Nothing to approve/);
    assert.ok(denied.includes("approvals"));
  });
  it("asks before hiding an event and offers to show a hidden one", () => {
    assert.match(page("event"), /Hide this event\?/);
    assert.match(page("event"), /name="hidden" value="yes"/);
    assert.match(page("hiddenEvent"), /name="hidden" value="no"/);
    assert.match(page("hiddenEvent"), />Show again</);
    assert.match(page("hiddenEvents"), /Hidden from runners/);
  });
  it("styles with tokens only and without animation", () => {
    for (const file of ["src/app/dashboard/admin/approvals/approvals.css", "src/components/review-notices.css"]) {
      assert.doesNotMatch(read(file).replace(/\/\*[\s\S]*?\*\//g, ""), /#[0-9a-fA-F]{3,8}\b|oklch\(|rgb\(|transition|animation/);
    }
  });
});
