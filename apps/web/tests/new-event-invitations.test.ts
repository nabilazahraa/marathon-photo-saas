import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { ROLE_GIVES, acceptButtonClass, organizationInitials } from "../src/lib/invitation-page.ts";
import { INVALID_TIMEZONE_HINT, NEW_EVENT_STEPS, NOT_SCHEDULED, startReadback } from "../src/lib/new-event.ts";
import { setupChecklist } from "../src/lib/organizer-dashboard.ts";
import { MEMBERSHIP_ROLES } from "../src/lib/roles.ts";
import type { OrganizerEvent } from "../src/lib/types.ts";

// P6-038: the staff New event and Invitations pages from the approved round 34 boards
// (StaffNewEvent-f4mw, StaffNewEventStates-et3r, StaffInvitations-dw4l, StaffInvitationsStates-6wzn).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const NEW = "src/app/dashboard/o/[orgId]/(org)/events/new";
const newPage = read(`${NEW}/page.tsx`);
const whenFields = read(`${NEW}/WhenFields.tsx`);
const newCss = read(`${NEW}/new-event.css`);
const orgActions = read("src/app/dashboard/o/[orgId]/(org)/actions.ts");
const invPage = read("src/app/invitations/page.tsx");
const invActions = read("src/app/invitations/actions.ts");
const invCss = read("src/app/invitations/invitations.css");
const invLib = read("src/lib/invitations.ts");
const newForm = newPage + whenFields;

function selectors(css: string): string[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]+\{/g, "");
  const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
  return [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
}

describe("New event: the read-back", () => {
  it("rewords the typed start in the typed timezone, without converting it", () => {
    assert.equal(startReadback("2027-02-14T19:00", "Asia/Karachi"), "14 Feb 2027, 19:00 (Asia/Karachi)");
    assert.equal(startReadback("2027-11-03T07:05:00", " Europe/London "), "3 Nov 2027, 07:05 (Europe/London)");
    assert.equal(startReadback("2027-02-14T19:00", ""), "14 Feb 2027, 19:00");
  });

  it("says not scheduled with no start, or one it cannot read", () => {
    assert.equal(NOT_SCHEDULED, "Not scheduled. Add a start date before publishing.");
    for (const value of ["", "  ", "2027-13-01T10:00", "2027-02-14", "14/02/2027 19:00", "2027-02-14T25:00"]) {
      assert.equal(startReadback(value, "Asia/Karachi"), NOT_SCHEDULED, value);
    }
  });
});

describe("New event: the page", () => {
  it("keeps the role gate, the server action and every field name", () => {
    assert.match(newPage, /if \(!roleAllows\(org\.role, "manage"\)\) notFound\(\);/);
    assert.match(newPage, /<form className="hm-ne-form" action=\{createEvent\}>/);
    assert.match(newPage, /<input type="hidden" name="organizationId" value=\{org\.id\} \/>/);
    for (const field of ["name", "slug", "timezoneName", "startsAt", "locationLabel", "galleryMode"]) {
      assert.match(newForm, new RegExp(`name="${field}"`), field);
    }
    assert.match(newPage, /pattern="\[a-z0-9\]\+\(-\[a-z0-9\]\+\)\*"/);
    assert.match(newPage, /value="paid" defaultChecked/);
    assert.match(newPage, /value="free"/);
    assert.match(whenFields, /defaultValue=\{DEFAULT_TIMEZONE\}/);
    // The action is unchanged: same fields, same validation, the new event's overview with "Created."
    assert.match(orgActions, /galleryMode: oneOf\(form, "galleryMode", \["paid", "free"\] as const\)/);
    assert.match(orgActions, /return \{ notice: "created", path: `\/dashboard\/o\/\$\{organizationId\}\/events\/\$\{event\.id\}` \};/);
  });

  it("has one lime button and an outlined Cancel back to the events list", () => {
    assert.equal(newForm.match(/hm-btn--primary/g)?.length, 1);
    assert.match(newPage, /hm-btn hm-btn--secondary hm-btn--small hm-ne__cancel" href=\{`\/dashboard\/o\/\$\{org\.id\}`\}>Cancel</);
    assert.match(newPage, />Create draft event</);
    assert.match(newPage, /Drafts are private\. Nothing is public until you publish\./);
  });

  it("uses the board's wording for the three sections, the gallery rows and the read-back", () => {
    for (const text of [
      ">Name<", "On the event page, the event card and runners’ emails",
      ">When and where<", "A start time is required before publishing",
      ">Gallery<", "Change it later under Gallery mode",
      "Runners buy their photos.", "fotosho keeps 20% of each sale.", "Runners get their photos at no cost.",
      "Owners and admins can create events.", ">After you create it<",
    ]) assert.ok(newPage.includes(text), text);
    assert.ok(whenFields.includes("In the event’s timezone. Optional for now."));
    assert.ok(whenFields.includes("Runners will see"));
    assert.match(whenFields, /\{startReadback\(start, zone\)\}/);
  });

  it("lists the overview's six setup steps word for word", () => {
    const draft: OrganizerEvent = {
      id: "20000000-0000-4000-8000-000000000001", organizationId: "10000000-0000-4000-8000-00000000000a",
      slug: "x", name: "x", startsAt: null, timezoneName: "Asia/Karachi", locationLabel: null, galleryMode: "paid",
      status: "draft", publishedAt: null, brandPrimaryColor: null, hasLogo: false, hasCover: false,
    };
    const steps = setupChecklist({ event: draft, activeRaces: 0, checkpoints: 0, rosterHasRunners: false, photographers: 0, prices: 0 });
    assert.deepEqual(NEW_EVENT_STEPS, steps.map(({ title, detail }) => ({ title, detail })));
  });

  it("explains an invalid refusal as usually the timezone, and keeps the plain refusal", () => {
    assert.match(newPage, /\(Array\.isArray\(query\.error\) \? query\.error\[0\] : query\.error\) === "invalid"/);
    assert.match(newPage, /<Flash params=\{query\} \/>/);
    assert.equal(INVALID_TIMEZONE_HINT, "This is usually a timezone that is not in the list. Pick a timezone from the list, for example Asia/Karachi.");
  });

  it("ships no New tags or board samples", () => {
    for (const text of ["tag--new", ">New<", "Rivertown", "Lahore Night Run", "Gulberg", "ayesha"]) {
      assert.ok(!newForm.includes(text), text);
    }
  });
});

describe("Invitations: display only", () => {
  it("keeps the reads, the accept form and the action exactly as they were", () => {
    assert.match(invPage, /const \[viewer, invitations\] = await load\(Promise\.all\(\[loadViewer\(client\), loadInvitations\(client\)\]\)\);/);
    assert.match(invPage, /<form className="hm-inv__form" action=\{acceptInvitation\}>/);
    assert.match(invPage, /<input type="hidden" name="membershipId" value=\{invitation\.membershipId\} \/>/);
    assert.match(invPage, /<input type="hidden" name="invitationRevision" value=\{invitation\.invitationRevision\} \/>/);
    assert.match(invActions, /return \{ notice: "invitation_accepted", path \};/);
    assert.match(invLib, /await client\.send\("POST", `\/v1\/staff\/invitations\/\$\{id\}\/accept`, \{ body: \{ invitationRevision \} \}\);/);
    assert.match(invPage, /<SignOutForm action=\{signOut\}/);
  });

  it("sits on the staff sign-in card with its one-row footer", () => {
    assert.match(invPage, /import "\.\.\/login\/login\.css";/);
    assert.match(invPage, /<div className="hm hm-auth-page">/);
    assert.match(invPage, /<div className="hm-auth__card">/);
    assert.match(invPage, /<QuietFooter credits=\{<PhotoCredit \/>\} \/>/);
  });

  it("offers Back to dashboard only to someone who already has a dashboard", () => {
    assert.match(invPage, /\{canUseDashboard\(viewer\) \? <Link className="hm-link hm-inv-back" href="\/dashboard">Back to dashboard<\/Link> : null\}/);
  });

  it("shows refusals in the error style and notices plainly", () => {
    assert.match(invPage, /\{notice \? <p className="hm-auth__flash" role="status">\{notice\}<\/p> : null\}/);
    assert.match(invPage, /\{error \? <p className="hm-auth__flash hm-auth__flash--error" role="alert">\{error\}<\/p> : null\}/);
    assert.ok(invPage.includes("No invitations waiting"));
    assert.ok(invPage.includes("When an organization invites this email address, the invitation appears here."));
    assert.ok(invPage.includes("Accepting an invitation gives you that role’s access in the organization."));
  });

  it("makes the first Accept lime and every later one ink", () => {
    assert.equal(acceptButtonClass(0), "hm-btn hm-btn--primary");
    assert.equal(acceptButtonClass(1), "hm-btn hm-inv-ink");
    assert.equal(acceptButtonClass(5), "hm-btn hm-inv-ink");
    assert.match(invPage, /className=\{acceptButtonClass\(index\)\}/);
    assert.ok(!invPage.includes("hm-btn--primary"), "no other lime button");
  });

  it("says in plain words what each role gives", () => {
    for (const role of MEMBERSHIP_ROLES) assert.ok(ROLE_GIVES[role].endsWith("."), role);
    assert.equal(ROLE_GIVES.photographer, "Uploads to the events they add you to.");
    assert.equal(ROLE_GIVES.admin, "Runs every event; can’t change owners or admins.");
    assert.equal(ROLE_GIVES.billing, "Prices, sales and payouts.");
  });

  it("draws the organization tile from its own name", () => {
    assert.equal(organizationInitials("Rivertown Runners"), "RR");
    assert.equal(organizationInitials("demo sports pakistan"), "DS");
    assert.equal(organizationInitials("Ödön"), "Ö");
    assert.equal(organizationInitials("  - & "), "·");
  });

  it("shows no address it does not have, no New tags and no samples", () => {
    for (const text of ["Signed in as", "tag--new", "bilal", "Rivertown", "Demo Sports", "example.invalid"]) {
      assert.ok(!invPage.includes(text), text);
    }
  });
});

describe("round 34 styles", () => {
  it("stay in hm- classes and use no animation", () => {
    for (const [name, css] of [["new-event.css", newCss], ["invitations.css", invCss]] as const) {
      for (const selector of selectors(css)) assert.match(selector, /^\.hm\b|^\.hm-/, `${name}: ${selector}`);
      const rules = css.replace(/\/\*[\s\S]*?\*\//g, "");
      assert.ok(!/transition|animation/.test(rules), name);
      assert.ok(!/letter-spacing: 0\.\d|font-variant: small-caps/.test(rules), name);
    }
  });
});
