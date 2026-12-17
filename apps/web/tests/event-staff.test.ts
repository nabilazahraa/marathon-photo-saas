import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  STAFF_ERRORS,
  adminsPhrase,
  ledger,
  nameList,
  optionLabel,
  parsePerson,
  personValue,
  removeCopy,
  staffFlash,
  staffView,
} from "../src/lib/event-staff.ts";
import type { Member, StaffAssignment } from "../src/lib/types.ts";

// P6-024: the event Staff page from the approved round 20 boards (StaffEventStaff-9f9j,
// StaffEventStaffStates-8q4a). Owner decisions: no event-role select (photographers are added
// as photographers, everyone else as viewer), who can do what worked out from the real rules,
// an add picker, Remove confirmed in the page, no 'not on this event' or 'always on' sections.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const page = read(`${DIR}/staff/page.tsx`);
const css = read(`${DIR}/staff/staff.css`);
const actions = read(`${DIR}/actions.ts`);
const dialog = read("src/components/ConfirmDialog.tsx");
const squash = (s: string) => s.replace(/\s+/g, " ");

const EVENT = "aaaaaaaa-0000-4000-8000-000000000001";
const mid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const member = (n: number, displayName: string | null, role: string, status = "active"): Member => ({
  membershipId: mid(n),
  userId: mid(100 + n),
  email: `m${n}@example.invalid`,
  displayName,
  role,
  status,
  createdAt: "2026-12-01T00:00:00Z",
});
const assign = (n: number, eventRole: string, status = "active"): StaffAssignment => ({ membershipId: mid(n), eventId: EVENT, eventRole, status });

const owner = member(1, "Olive Owner", "owner");
const admin = member(2, "Adam Admin", "admin");
const team: Member[] = [
  owner,
  admin,
  member(3, "Pia Photo", "photographer"),
  member(4, "Paul Photo", "photographer"),
  member(5, "Bea Billing", "billing"),
  member(6, "Vic Viewer", "viewer"),
  member(7, null, "photographer", "invited"),
  member(8, "Rex Removed", "photographer", "revoked"),
  member(9, "Ola Other", "photographer"),
];

describe("staffView: who is on the event and who can be added", () => {
  it("lists active and invited non-admins with an active assignment, photographers first", () => {
    const view = staffView(team, [assign(3, "photographer"), assign(5, "manager"), assign(7, "photographer"), assign(4, "photographer"), assign(8, "photographer")]);
    assert.deepEqual(view.onEvent.map((p) => p.name), ["m7@example.invalid", "Paul Photo", "Pia Photo", "Bea Billing"]);
    assert.equal(view.onEvent[0]!.email, null, "the email is not repeated when it is the name");
    assert.equal(view.onEvent[0]!.invited, true);
    assert.deepEqual(view.onEvent.map((p) => p.eventRole), ["photographer", "photographer", "photographer", "viewer"]);
    assert.deepEqual(view.onEvent.find((p) => p.role === "billing")!.abilities, ["sell", "see"]);
    assert.deepEqual(view.admins.map((p) => p.name), ["Olive Owner", "Adam Admin"]);
  });

  it("offers everyone else who is active or invited, grouped by what adding them allows", () => {
    const view = staffView(team, [assign(3, "photographer"), assign(9, "photographer", "revoked")]);
    assert.equal(view.picker, "pick");
    assert.deepEqual(view.groups.map((g) => g.label), [
      "Photographers: can upload photos",
      "Billing: can run prices and sales",
      "Viewers: can see the event",
    ]);
    const photographers = view.groups[0]!.people;
    assert.deepEqual(photographers.map(optionLabel), [
      "m7@example.invalid, invitation not accepted",
      "Ola Other (m9@example.invalid), was on this event",
      "Paul Photo (m4@example.invalid)",
    ]);
    assert.ok(!view.groups.flatMap((g) => g.people).some((p) => ["owner", "admin"].includes(p.role)), "owners and admins are never offered");
    assert.ok(!view.groups.flatMap((g) => g.people).some((p) => p.name === "Rex Removed"), "removed members are never offered");
    assert.deepEqual(view.groups[1]!.people.map(personValue), [`viewer:${mid(5)}`], "billing members are added as viewer");
  });

  it("says when nobody is left to add, and when the organization has nobody to add", () => {
    const all = staffView([owner, admin, member(3, "Pia Photo", "photographer")], [assign(3, "photographer")]);
    assert.equal(all.picker, "all");
    assert.deepEqual(all.groups, []);
    const none = staffView([owner, admin, member(8, "Rex Removed", "photographer", "revoked")], []);
    assert.equal(none.picker, "none");
    assert.deepEqual(none.onEvent, []);
  });
});

describe("the picker value carries the event role the page saw", () => {
  it("round-trips and refuses anything else", () => {
    assert.deepEqual(parsePerson(`photographer:${mid(3)}`), { eventRole: "photographer", membershipId: mid(3) });
    assert.deepEqual(parsePerson(`viewer:${mid(3).toUpperCase()}`), { eventRole: "viewer", membershipId: mid(3) });
    for (const bad of [null, "", mid(3), `manager:${mid(3)}`, `editor:${mid(3)}`, "viewer:nope", `viewer:${mid(3)}/x`, `:${mid(3)}`]) {
      assert.equal(parsePerson(bad), null, String(bad));
    }
  });
});

describe("who can do what here (the real rules)", () => {
  const view = staffView(team, [assign(3, "photographer"), assign(4, "photographer"), assign(5, "viewer"), assign(7, "photographer")]);

  it("counts and names each line; invited people get nothing until they accept", () => {
    const [upload, sell, see, change] = ledger(view, true);
    assert.equal(upload!.n, 4);
    assert.equal(upload!.then, "Paul Photo and Pia Photo, plus your 2 owners and admins");
    assert.equal(upload!.window, "open");
    assert.equal(upload!.warn, false);
    assert.equal(sell!.n, 3);
    assert.equal(sell!.then, "Bea Billing, plus your 2 owners and admins");
    assert.equal(sell!.sub, "Prices, gallery mode, coupons, refunds and payment settings");
    assert.equal(see!.n, 5);
    assert.equal(see!.then, "Everyone above");
    assert.equal(change!.n, 2);
    assert.equal(change!.what, "Change the event");
    assert.equal(change!.then, "Olive Owner (owner) and Adam Admin (admin), on every event");
    assert.equal(change!.sub, "Details, races, roster, matches and staff");
  });

  it("warns when the upload window is closed, and leaves the window out when it was not loaded", () => {
    assert.equal(ledger(view, false)[0]!.window, "closed");
    assert.equal(ledger(view, false)[0]!.warn, true);
    assert.equal(ledger(view, null)[0]!.window, null);
    assert.equal(ledger(view, null)[0]!.warn, false);
  });

  it("warns when only owners and admins can upload", () => {
    const empty = ledger(staffView(team, []), true);
    assert.equal(empty[0]!.n, 2);
    assert.equal(empty[0]!.warn, true);
    assert.equal(empty[0]!.then, "Only your 2 owners and admins. Add photographers below so they can upload.");
    assert.equal(empty[1]!.then, "Your 2 owners and admins");
    assert.equal(empty[2]!.then, "Your 2 owners and admins");
  });

  it("names viewers on the See line", () => {
    const withViewer = ledger(staffView(team, [assign(3, "photographer"), assign(6, "viewer")]), true);
    assert.equal(withViewer[2]!.n, 4);
    assert.equal(withViewer[2]!.then, "Everyone above, plus Vic Viewer");
    const onlyViewer = ledger(staffView(team, [assign(6, "viewer")]), true);
    assert.equal(onlyViewer[2]!.then, "Vic Viewer, plus your 2 owners and admins");
  });

  it("joins names and the owners and admins in plain words", () => {
    assert.equal(nameList([]), "");
    assert.equal(nameList(["A"]), "A");
    assert.equal(nameList(["A", "B", "C"]), "A, B and C");
    assert.equal(nameList(["A", "B", "C", "D", "E", "F"]), "A, B, C, D and 2 more");
    assert.equal(adminsPhrase([{ role: "owner" }]), "your owner");
    assert.equal(adminsPhrase([{ role: "admin" }]), "your admin");
    assert.equal(adminsPhrase([{ role: "owner" }, { role: "owner" }, { role: "admin" }]), "your 3 owners and admins");
  });
});

describe("Remove says what the person loses", () => {
  const view = staffView(team, [assign(3, "photographer"), assign(5, "viewer"), assign(6, "viewer"), assign(7, "photographer")]);
  const of = (name: string) => removeCopy(view.onEvent.find((p) => p.name === name)!);

  it("photographers: unfinished uploads stop, photos still being checked are dropped", () => {
    assert.deepEqual(of("Pia Photo"), {
      title: "Remove Pia Photo from this event?",
      body: "They can no longer upload photos to this event or see it.",
      points: [
        "Uploads they started and have not finished stop.",
        "Photos already in the photo library stay. Photos still being checked are dropped.",
        "You can add them again later.",
      ],
    });
  });

  it("billing members, viewers and invited people", () => {
    assert.equal(of("Bea Billing").body, "They can no longer change this event’s prices, coupons or refunds, or see its sales or the event.");
    assert.equal(of("Vic Viewer").body, "They can no longer see this event.");
    assert.equal(of("m7@example.invalid").body, "They will not get access to this event when they accept their invitation.");
    assert.deepEqual(of("Vic Viewer").points, ["You can add them again later."]);
  });
});

describe("status lines after adding and removing", () => {
  it("names the person from the loaded members, never from the address", () => {
    assert.equal(staffFlash({ notice: "saved", added: mid(3) }, team).notice, "Pia Photo added. They can upload photos to this event while the upload window is open.");
    assert.equal(staffFlash({ notice: "saved", added: mid(3) }, team).added, mid(3));
    assert.equal(staffFlash({ notice: "saved", added: mid(5) }, team).notice, "Bea Billing added. They can run this event’s prices and sales.");
    assert.equal(staffFlash({ notice: "saved", added: mid(6) }, team).notice, "Vic Viewer added. They can see this event.");
    assert.equal(staffFlash({ notice: "saved", added: mid(7) }, team).notice, "m7@example.invalid added. They can upload photos here once they accept their invitation.");
    assert.equal(staffFlash({ notice: "saved", removed: mid(4) }, team).notice, "Paul Photo removed from this event.");
    // Unknown or malformed ids fall back to the shared message.
    assert.equal(staffFlash({ notice: "saved", added: mid(77) }, team).notice, "Saved.");
    assert.equal(staffFlash({ notice: "saved", added: "<b>x</b>" }, team).notice, "Saved.");
    assert.equal(staffFlash({}, team).notice, null);
  });

  it("words the staff errors as the board does, and keeps the shared ones otherwise", () => {
    assert.equal(staffFlash({ error: "conflict" }, team).error, "This person was removed from your organization, so they can’t be added. Invite them again from Staff and invitations.");
    assert.equal(staffFlash({ error: "stale" }, team).error, "Their role changed since the page loaded, so nothing was saved. Refresh the page and try again.");
    assert.equal(staffFlash({ error: "forbidden" }, team).error, "You don’t have access to change this event’s staff.");
    assert.equal(staffFlash({ error: "not_found" }, team).error, "That person or event could not be found. Refresh the page.");
    assert.equal(staffFlash({ error: "failed" }, team).error, "Something went wrong. Try again.");
    assert.equal(staffFlash({ error: "invalid" }, team).error, "Some values are invalid. Check the form and try again.");
    assert.equal(staffFlash({ error: "made-up" }, team).error, null);
    assert.ok(Object.keys(STAFF_ERRORS).length === 5);
  });
});

describe("the page (P6-024)", () => {
  it("keeps the staff role gate and reads the same lists, plus the upload window as an extra", () => {
    assert.match(page, /await requireEvent\(orgId, eventId, "staff"\);/);
    assert.match(page, /load\(client\.get<Page<StaffAssignment>>\(`\$\{api\}\/staff`\)\)/);
    assert.match(page, /load\(client\.get<Page<Member>>\(`\/v1\/organizer\/organizations\/\$\{org\.id\}\/members`\)\)/);
    assert.match(page, /optional\(client\.get<UploadWindow>\(`\$\{api\}\/upload-window`\)\)/);
    assert.equal((page.match(/client\.get</g) ?? []).length, 3);
    assert.match(page, /if \(error instanceof ApiError && error\.status === 401\) redirect\("\/auth\/expired"\);/);
  });

  it("has no event-role select, and no 'not on this event' or 'always on every event' sections", () => {
    assert.doesNotMatch(page, /name="eventRole" ?(defaultValue|aria-label)|<select name="eventRole"/);
    assert.doesNotMatch(page, /EVENT_ROLES/);
    assert.doesNotMatch(page, /"?>?(Not on this event|Always on every event)\b/);
    assert.match(page, /<select name="person" required defaultValue="">/);
    assert.match(page, /<input type="hidden" name="eventRole" value=\{person\.eventRole\} \/>/);
  });

  it("shows the board's wording", () => {
    for (const text of [
      "Who can work on this event. Owners and admins always can; photographers and other members need adding here.",
      "Who can do what here",
      "Worked out from the people below and your owners and admins",
      "On this event",
      "Add someone to this event",
      "Choose a person",
      "Add to event",
      "Active and invited members of your organization who are not on this event. Invited people get access once they accept.",
      "Nobody is on this event yet",
      "Only owners and admins can work on it.",
      " Add photographers from the list below so they can upload on race day.",
      "No one to add yet",
      "Invite photographers or other staff to your organization first. They can be added here as soon as you invite them.",
      "Everyone is on this event",
      "Everyone in your organization is on this event. Invite someone new to add more.",
      "Upload window open: they can upload now",
      "Upload window closed: nobody can upload now, owners and admins included.",
      "Open it on the Upload page",
      "Organization role",
      "What they can do here",
      'confirmLabel="Remove from event"',
    ]) assert.ok(page.includes(text), text);
    assert.match(squash(page), /\{added === 1 \? "1 person added" : `\$\{added\} people added`\}/);
  });

  it("ships no sample people from the boards and no New tag", () => {
    for (const sample of ["Sana", "Bilal", "Omar", "Hira", "Danish", "Zoya", "Faisal", "Ayesha", "Kamran", "Rivertown", "example.invalid"]) {
      assert.ok(!page.includes(sample), sample);
    }
    assert.doesNotMatch(page, />New</);
  });

  it("uses one outlined Invite someone link and no lime button", () => {
    assert.doesNotMatch(page, /hm-btn--primary/);
    assert.match(page, /<Link className="hm-btn hm-btn--secondary hm-btn--small" href=\{`\/dashboard\/o\/\$\{org\.id\}\/members`\} prefetch=\{false\}>Invite someone<LinkPending \/><\/Link>/);
  });
});

describe("the staff actions", () => {
  it("adds with the event role the page saw and removes with the person's own", () => {
    assert.match(actions, /export async function addStaff\(form: FormData\)/);
    assert.match(actions, /const person = parsePerson\(form\.get\("person"\)\);/);
    assert.match(actions, /await saveAssignment\(s\.api, person\.membershipId, person\.eventRole, "active"\);/);
    assert.match(actions, /export async function removeStaff\(form: FormData\)/);
    assert.match(actions, /await saveAssignment\(s\.api, membershipId, oneOf\(form, "eventRole", STAFF_EVENT_ROLES\), "revoked"\);/);
    assert.match(actions, /send\("PUT", `\$\{api\}\/staff\/\$\{membershipId\}`, \{ body: \{ eventRole, status \} \}\)/);
    assert.match(actions, /if \(error instanceof ApiError && error\.status === 422\) throw new FormError\("role changed", "stale"\);/);
    assert.match(actions, /path: `\$\{s\.base\}\/staff\?added=\$\{person\.membershipId\}`/);
    assert.match(actions, /path: `\$\{s\.base\}\/staff\?removed=\$\{membershipId\}`/);
    assert.doesNotMatch(actions, /assignStaff/);
  });
});

describe("the confirm box takes a list (P6-024, optional)", () => {
  it("renders points, a separate confirm label and a hidden label only when given", () => {
    assert.match(dialog, /\{hiddenLabel \? <span className="visually-hidden">\{hiddenLabel\}<\/span> : null\}/);
    assert.match(squash(dialog), /\{points && points\.length > 0 \? <ul className="hm-confirm__points">/);
    assert.match(dialog, /\{confirmLabel \?\? label\}/);
  });
});

describe("staff.css", () => {
  it("keeps to the hm- system: prefixed selectors, tokens, no animation or tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 20);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition|animation|@keyframes/);
    assert.doesNotMatch(plain, /letter-spacing: (?!0;)/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,6}\b/i, "colours come from tokens");
    assert.match(plain, /min-height: 44px/);
  });
});
