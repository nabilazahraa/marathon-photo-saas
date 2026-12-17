import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  ORG_STAFF_ERRORS,
  ROLE_COPY,
  afterAccepting,
  canInviteAgain,
  changeConsequence,
  invitePrefill,
  offerFor,
  orgStaffFlash,
  orgStaffView,
  removeCopy,
  removedLine,
  withdrawCopy,
  worksOn,
} from "../src/lib/org-staff.ts";
import type { Member } from "../src/lib/types.ts";

// P6-033: the organization's Staff and invitations page from the approved round 29 boards
// (StaffOrgTeam-crh2, StaffOrgTeamChange-jnxb, StaffOrgTeamStates-knmd).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/(org)";
const page = read(`${DIR}/members/page.tsx`);
const rows = read(`${DIR}/members/StaffRows.tsx`);
const css = read(`${DIR}/members/members.css`);
const actions = read(`${DIR}/actions.ts`);
const squash = (s: string) => s.replace(/\s+/g, " ");

const mid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const member = (n: number, displayName: string | null, role: string, status = "active"): Member => ({
  membershipId: mid(n),
  userId: mid(100 + n),
  email: `m${n}@example.invalid`,
  displayName,
  role,
  status,
  createdAt: "2026-11-02T10:00:00Z",
});

const owner = member(1, "Olive Owner", "owner");
const admin = member(2, "Adam Admin", "admin");
const photographer = member(3, "Pia Photo", "photographer");
const billing = member(5, "Bea Billing", "billing");
const viewer = member(6, "Vic Viewer", "viewer");
const invitedPhotographer = member(7, null, "photographer", "invited");
const invitedAdmin = member(8, null, "admin", "invited");
const removedPhotographer = member(9, "Rex Removed", "photographer", "revoked");
const removedAdmin = member(10, "Ann Removed", "admin", "revoked");
const all = [owner, admin, photographer, billing, viewer, invitedPhotographer, invitedAdmin, removedPhotographer, removedAdmin];
const view = orgStaffView(all);
const row = (n: number) => [...view.team, ...view.waiting, ...view.removed].find((r) => r.membershipId === mid(n))!;

describe("orgStaffView: the team, the invitations and the removed", () => {
  it("splits by status and counts each", () => {
    assert.deepEqual(view.counts, { active: 5, waiting: 2, removed: 2 });
    assert.deepEqual(view.team.map((r) => r.name), ["Olive Owner", "Adam Admin", "Pia Photo", "Bea Billing", "Vic Viewer"]);
    assert.deepEqual(view.waiting.map((r) => r.email), ["m7@example.invalid", "m8@example.invalid"]);
    assert.deepEqual(view.removed.map((r) => r.name), ["Rex Removed", "Ann Removed"]);
  });

  it("names people by display name, else email; marks billing and viewer as no longer offered", () => {
    assert.equal(row(7).name, "m7@example.invalid");
    assert.equal(row(7).displayName, null);
    assert.equal(row(5).paused, true);
    assert.equal(row(6).paused, true);
    assert.equal(row(3).paused, false);
    assert.equal(row(1).added, "2 Nov 2026");
    assert.equal(row(1).roleShort, "Everything");
    assert.equal(row(2).roleShort, "All but owners and admins");
  });

  it("keeps an unknown role as it came and offers nothing for it", () => {
    const odd = orgStaffView([member(11, "Odd", "auditor")]).team[0]!;
    assert.equal(odd.role, null);
    assert.equal(odd.roleLabel, "auditor");
    assert.deepEqual(offerFor("owner", odd), { why: "Only an owner can change this" });
  });

  it("says where each role works", () => {
    assert.equal(worksOn("owner"), "Every event");
    assert.equal(worksOn("admin"), "Every event");
    assert.equal(worksOn("photographer"), "Events they’re added to");
    assert.equal(worksOn("viewer"), "Events they’re added to");
  });
});

describe("what the page offers (the API's rules)", () => {
  it("owners may change anyone to owner, admin or photographer, never to billing or viewer", () => {
    for (const n of [1, 2, 3, 5, 6, 7, 8]) assert.deepEqual(offerFor("owner", row(n)), { roles: ["owner", "admin", "photographer"] });
  });

  it("admins never touch owners or admins, and only move others to photographer", () => {
    assert.deepEqual(offerFor("admin", row(1)), { why: "Only an owner can change this" });
    assert.deepEqual(offerFor("admin", row(2)), { why: "Only an owner can change this" });
    assert.deepEqual(offerFor("admin", row(8)), { why: "Only an owner can change this" });
    // A photographer can only stay a photographer: Remove, but no role editor.
    assert.deepEqual(offerFor("admin", row(3)), { roles: [] });
    assert.deepEqual(offerFor("admin", row(7)), { roles: [] });
    assert.deepEqual(offerFor("admin", row(5)), { roles: ["photographer"] });
    assert.deepEqual(offerFor("admin", row(6)), { roles: ["photographer"] });
  });

  it("invite again only where the API would accept it", () => {
    assert.equal(canInviteAgain("owner", row(9)), true);
    assert.equal(canInviteAgain("owner", row(10)), true);
    assert.equal(canInviteAgain("admin", row(9)), true);
    assert.equal(canInviteAgain("admin", row(10)), false);
    assert.equal(canInviteAgain("photographer", row(9)), false);
  });

  it("fills the invite form from the loaded removed people, by membership id only", () => {
    assert.deepEqual(invitePrefill({ again: mid(9) }, view, "owner"), { email: "m9@example.invalid", role: "photographer" });
    assert.deepEqual(invitePrefill({ again: mid(10) }, view, "owner"), { email: "m10@example.invalid", role: "admin" });
    assert.equal(invitePrefill({ again: mid(10) }, view, "admin"), null);
    assert.equal(invitePrefill({ again: mid(3) }, view, "owner"), null, "active people are not invited again");
    assert.equal(invitePrefill({ again: "m9@example.invalid" }, view, "owner"), null);
    assert.equal(invitePrefill({}, view, "owner"), null);
    const removedBilling = orgStaffView([member(12, "Bo", "billing", "revoked")]);
    assert.deepEqual(invitePrefill({ again: mid(12) }, removedBilling, "owner"), { email: "m12@example.invalid", role: "photographer" });
    assert.deepEqual(invitePrefill({ again: mid(12) }, removedBilling, "admin"), { email: "m12@example.invalid", role: "photographer" });
  });
});

describe("the wording", () => {
  it("describes each role", () => {
    assert.equal(ROLE_COPY.photographer.long, "Uploads to the events you add them to, while the upload window is open.");
    assert.equal(ROLE_COPY.admin.long, "Works on every event and manages staff and payouts, except owners and admins.");
    assert.equal(ROLE_COPY.owner.long, "Everything, including other owners and admins.");
  });

  it("the role editor's consequence line", () => {
    assert.equal(
      changeConsequence(row(3)),
      "Saving a different role takes Pia Photo off every event they were added to. As an owner or admin they work on every event anyway; in any other role, add them again on each event’s Staff page.",
    );
  });

  it("Remove says what the person loses, by role", () => {
    assert.deepEqual(removeCopy(row(3), "Sample Club"), {
      title: "Remove Pia Photo?",
      body: "They lose access to Sample Club immediately.",
      points: ["They come off every event they were added to.", "Uploads they started and haven’t finished stop.", "You can invite them again later."],
    });
    assert.deepEqual(removeCopy(row(2), "Sample Club").points, ["Uploads they started and haven’t finished stop.", "You can invite them again later."]);
    assert.deepEqual(removeCopy(row(6), "Sample Club").points, ["They come off every event they were added to.", "You can invite them again later."]);
  });

  it("Withdraw, the path's last step and the removed line", () => {
    assert.deepEqual(withdrawCopy(row(7)), {
      title: "Withdraw this invitation?",
      body: "m7@example.invalid won’t see it under Invitations any more.",
      points: ["You can invite them again later."],
    });
    assert.deepEqual(afterAccepting("photographer"), { title: "On an event", note: "You add them" });
    assert.deepEqual(afterAccepting("admin"), { title: "Every event", note: "Once they accept" });
    assert.equal(removedLine(row(9)), "Was a photographer. Access removed.");
    assert.equal(removedLine(row(10)), "Was an admin. Access removed.");
  });

  it("words a refused invitation or change for this page, and keeps the shared messages otherwise", () => {
    assert.equal(orgStaffFlash({ on: "invite", error: "conflict" }).error, "That email is already on your team or has an invitation waiting.");
    assert.equal(orgStaffFlash({ on: "member", error: "conflict" }).error, ORG_STAFF_ERRORS.member.conflict);
    assert.equal(orgStaffFlash({ on: "member", error: "forbidden" }).error, "You don't have permission to do that.");
    assert.equal(orgStaffFlash({ error: "conflict" }).error, "That conflicts with existing data (for example a duplicate web address name, code or email).");
    assert.equal(orgStaffFlash({ on: "elsewhere", error: "conflict" }).error, "That conflicts with existing data (for example a duplicate web address name, code or email).");
    assert.equal(orgStaffFlash({ notice: "invited" }).notice, "Invitation recorded. Staff must sign in and explicitly accept it before receiving access.");
    assert.equal(orgStaffFlash({ notice: "saved" }).notice, "Saved.");
    assert.equal(orgStaffFlash({ error: "<script>" }).error, null);
  });
});

describe("the page (P6-033)", () => {
  it("keeps the staff role gate and the one members read", () => {
    assert.match(page, /await requireOrg\(\(await params\)\.orgId, "staff"\);/);
    assert.match(page, /client\.get<Page<Member>>\(`\/v1\/organizer\/organizations\/\$\{org\.id\}\/members`\)/);
    assert.equal((page.match(/client\.get</g) ?? []).length, 1);
  });

  it("keeps the actions and their field names", () => {
    assert.match(page, /<form className="hm-os-inv" action=\{inviteStaff\}>/);
    assert.match(page, /<input type="hidden" name="organizationId" value=\{org\.id\} \/>/);
    assert.match(page, /type="email"\s+name="email"\s+required\s+maxLength=\{320\}/);
    assert.match(page, /<input type="hidden" name="membershipId" value=\{target\.membershipId\} \/>/);
    assert.match(page, /<input type="hidden" name="intent" value="revoke" \/>/);
    assert.equal((page.match(/action=\{updateMember\}/g) ?? []).length, 2);
    // Role changes and removals still send only grantable roles or the revoked status.
    assert.equal(actions.match(/oneOf\(form, "role", GRANTABLE_ROLES\)/g)?.length, 2);
    assert.match(actions, /\{ status: "revoked" \}/);
    assert.match(actions, /act\(`\/dashboard\/o\/\$\{orgId\}\/members\?on=invite#invite`/);
    assert.match(actions, /act\(`\/dashboard\/o\/\$\{orgId\}\/members\?on=member`/);
    assert.match(actions, /return \{ notice: "invited", path: `\/dashboard\/o\/\$\{organizationId\}\/members` \};/);
    assert.match(actions, /return \{ notice: "saved", path: `\/dashboard\/o\/\$\{organizationId\}\/members` \};/);
  });

  it("offers only what the API allows: the why-not row instead of actions, no editor without a choice", () => {
    assert.match(page, /why=\{"why" in offer \? why\(offer\.why\) : null\}/);
    assert.match(page, /editor=\{"roles" in offer && offer\.roles\.length > 0 \? editor\(target, offer\.roles\) : null\}/);
    assert.match(page, /\{canInviteAgain\(org\.role, target\) \? \(/);
    assert.match(page, /\{roles\.length > 0 \? \(\s*<section className="hm-os-sec" aria-labelledby="os-invite" id="invite">/);
    assert.match(rows, /\{why \?\? \(/);
  });

  it("shows the board's wording", () => {
    for (const text of [
      "Staff and invitations",
      "and what each person can do. Owners and admins work on every event; photographers only on events they’re added to.",
      "Can sign in and work now",
      "Waiting to accept",
      "No access until they accept",
      "Can be invited again",
      "active. Billing and Viewer aren’t offered for new people any more; those who have them keep them.",
      "No longer offered",
      "Works on",
      "They can’t see any event until they sign in and accept.",
      "No name yet",
      "Under Invitations",
      "Invite someone",
      "They sign in with this email address and accept before they get access.",
      "Email address",
      "Only owners can invite owners and admins.",
      "Send invitation",
      "After you invite",
      "New to fotosho? They get an email with a temporary password. Already have a sign-in? No email is sent, so tell them yourself.",
      "They sign in and accept under Invitations. Until then they can’t see anything.",
      "Photographers: add them to an event on its Staff page.",
      "Before you change someone",
      "Takes them off every event they were added to.",
      "You can’t change it or remove yourself. Ask another owner.",
      "Can’t be removed or given another role. Make someone else an owner first.",
      "Can be invited again. An email that’s already active or invited can’t be.",
      "No invitations waiting",
      "Everyone you invited has accepted or been removed.",
      "Only you so far",
      "Invite photographers so they can upload on race day, or an admin to share the work.",
      "No longer offered. Pick another role to change it.",
      "Save role",
      'confirmLabel={confirmLabel}',
      '"Remove access"',
      '"Withdraw invitation"',
      "Invite again",
    ]) assert.ok(squash(page).includes(text), text);
    assert.match(rows, /Change role<span className="visually-hidden">: \{name\}<\/span>/);
    assert.match(rows, />\s*Cancel\s*</);
  });

  it("ships no sample people or numbers from the boards and no New tag", () => {
    for (const sample of ["Sana", "Bilal", "Omar", "Hira", "Danish", "Zoya", "Faisal", "Ayesha", "Kamran", "Rivertown", "example.invalid", "2 events", "No events yet"]) {
      assert.ok(!page.includes(sample), sample);
    }
    assert.doesNotMatch(page + rows, />New</);
  });

  it("has one lime button: Send invitation", () => {
    assert.equal((page.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(page, /<button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Send invitation<\/button>/);
  });

  it("confirms Remove and Withdraw in the page", () => {
    assert.match(page, /import \{ ConfirmDialog \} from/);
    assert.doesNotMatch(page, /ConfirmButton/);
  });
});

describe("members.css", () => {
  it("keeps to the hm- system: prefixed selectors, tokens, no animation or tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 40);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition|animation|@keyframes/);
    assert.doesNotMatch(plain, /letter-spacing: (?!0;)/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,6}\b/i, "colours come from tokens");
    assert.match(plain, /min-height: 44px/);
  });
});
