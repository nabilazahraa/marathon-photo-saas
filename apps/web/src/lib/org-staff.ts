/**
 * P6-033: the organization's Staff and invitations page (round 29), as pure functions. Who is
 * on the team, who is waiting to accept and who was removed; what each role allows in plain
 * words; which changes the page offers. The offers mirror the API's rules (routers/staff.py):
 * owners manage anyone, admins never touch owner or admin memberships, a removed membership
 * can't be changed (only invited again), and billing and viewer are not offered for new
 * grants (lib/roles.ts PAUSED_ROLES). The API remains the authority and rechecks everything.
 */
import { formatDate } from "../components/format.ts";
import { parseUuid } from "./ids.ts";
import { ERRORS, readFlash } from "./notices.ts";
import { invitableRoles, isMembershipRole, isPausedRole, managedRoles, roleAllows, roleLabel, type MembershipRole } from "./roles.ts";
import type { Member } from "./types.ts";

export interface RoleCopy {
  /** Under the role in the team table. */
  short: string;
  /** In the role rows of the invite form and the role editor. */
  long: string;
}

export const ROLE_COPY: Record<MembershipRole, RoleCopy> = {
  owner: { short: "Everything", long: "Everything, including other owners and admins." },
  admin: { short: "All but owners and admins", long: "Works on every event and manages staff and payouts, except owners and admins." },
  photographer: { short: "Uploads to their events", long: "Uploads to the events you add them to, while the upload window is open." },
  billing: { short: "Prices, sales and payouts", long: "Prices, sales and payouts on the events they’re added to." },
  viewer: { short: "Sees their events", long: "Sees the events they’re added to." },
};

export interface OrgStaffPerson {
  membershipId: string;
  /** The display name, or the email when there is none. */
  name: string;
  displayName: string | null;
  email: string;
  role: MembershipRole | null;
  /** "Owner", or the raw role when the API sends one this page doesn't know. */
  roleLabel: string;
  roleShort: string | null;
  /** Billing and viewer: kept by those who have them, not offered for new grants. */
  paused: boolean;
  added: string;
}

export interface OrgStaffView {
  team: OrgStaffPerson[];
  waiting: OrgStaffPerson[];
  removed: OrgStaffPerson[];
  counts: { active: number; waiting: number; removed: number };
}

function person(member: Member): OrgStaffPerson {
  const role = isMembershipRole(member.role) ? member.role : null;
  return {
    membershipId: member.membershipId,
    name: member.displayName?.trim() || member.email,
    displayName: member.displayName?.trim() || null,
    email: member.email,
    role,
    roleLabel: role ? roleLabel(role) : member.role,
    roleShort: role ? ROLE_COPY[role].short : null,
    paused: role !== null && isPausedRole(role),
    added: formatDate(member.createdAt, "UTC"),
  };
}

/** Splits the members the API returns by status: active, invited, revoked. */
export function orgStaffView(members: readonly Member[]): OrgStaffView {
  const team: OrgStaffPerson[] = [];
  const waiting: OrgStaffPerson[] = [];
  const removed: OrgStaffPerson[] = [];
  for (const member of members) {
    const row = person(member);
    if (member.status === "active") team.push(row);
    else if (member.status === "invited") waiting.push(row);
    else if (member.status === "revoked") removed.push(row);
  }
  return { team, waiting, removed, counts: { active: team.length, waiting: waiting.length, removed: removed.length } };
}

/** Role rows list the most common role first (board order: Photographer, Admin, Owner). */
const ROW_ORDER: readonly MembershipRole[] = ["photographer", "admin", "owner", "billing", "viewer"];

export function roleRowOrder(roles: readonly MembershipRole[]): MembershipRole[] {
  return [...roles].sort((a, b) => ROW_ORDER.indexOf(a) - ROW_ORDER.indexOf(b));
}

/** Owners and admins work on every event; everyone else on the events they are added to. */
export function worksOn(role: MembershipRole | null): string {
  return role === "owner" || role === "admin" ? "Every event" : "Events they’re added to";
}

/**
 * What the page offers for one active or invited person: `why` means no change at all, with
 * that reason shown instead; `roles` lists the roles the role editor offers (empty: no editor,
 * only Remove or Withdraw).
 */
export type Offer = { roles: MembershipRole[] } | { why: string };

export function offerFor(actor: MembershipRole, target: OrgStaffPerson): Offer {
  if (!target.role || !managedRoles(actor).includes(target.role)) return { why: "Only an owner can change this" };
  const roles = invitableRoles(actor);
  return { roles: roles.some((role) => role !== target.role) ? roles : [] };
}

/** The line under the role editor: saving a different role takes them off every event. */
export function changeConsequence(target: OrgStaffPerson): string {
  return `Saving a different role takes ${target.name} off every event they were added to. As an owner or admin they work on every event anyway; in any other role, add them again on each event’s Staff page.`;
}

export function removeCopy(target: OrgStaffPerson, orgName: string): { title: string; body: string; points: string[] } {
  const points: string[] = [];
  if (target.role !== "owner" && target.role !== "admin") points.push("They come off every event they were added to.");
  if (target.role && roleAllows(target.role, "upload")) points.push("Uploads they started and haven’t finished stop.");
  points.push("You can invite them again later.");
  return { title: `Remove ${target.name}?`, body: `They lose access to ${orgName} immediately.`, points };
}

export function withdrawCopy(target: OrgStaffPerson): { title: string; body: string; points: string[] } {
  return {
    title: "Withdraw this invitation?",
    body: `${target.email} won’t see it under Invitations any more.`,
    points: ["You can invite them again later."],
  };
}

/** The last step of a waiting invitation's path. */
export function afterAccepting(role: MembershipRole | null): { title: string; note: string } {
  return role === "owner" || role === "admin"
    ? { title: "Every event", note: "Once they accept" }
    : { title: "On an event", note: "You add them" };
}

/** "Was a photographer. Access removed." */
export function removedLine(target: OrgStaffPerson): string {
  const role = target.role ? roleLabel(target.role).toLowerCase() : target.roleLabel;
  const article = /^[aeiou]/i.test(role) ? "an" : "a";
  return `Was ${article} ${role}. Access removed.`;
}

/** Only removed people whose role this actor manages can be invited again (the API refuses the rest). */
export function canInviteAgain(actor: MembershipRole, target: OrgStaffPerson): boolean {
  return target.role !== null && managedRoles(actor).includes(target.role) && invitableRoles(actor).length > 0;
}

/**
 * Invite again fills the form: only the membership id travels in the address, and the email
 * comes from the removed people the page loaded, so nothing typed is reflected.
 */
export function invitePrefill(
  params: Record<string, string | string[] | undefined>,
  view: OrgStaffView,
  actor: MembershipRole,
): { email: string; role: MembershipRole } | null {
  const raw = params.again;
  const id = parseUuid(Array.isArray(raw) ? raw[0] : raw);
  if (!id) return null;
  const found = view.removed.find((row) => row.membershipId === id);
  if (!found || !canInviteAgain(actor, found)) return null;
  const roles = invitableRoles(actor);
  const role = found.role && roles.includes(found.role) ? found.role : "photographer";
  return { email: found.email, role };
}

/** The page's own wording for a refused invitation or change (?on=invite / ?on=member). */
export const ORG_STAFF_ERRORS: Record<"invite" | "member", Partial<Record<keyof typeof ERRORS, string>>> = {
  invite: {
    conflict: "That email is already on your team or has an invitation waiting.",
  },
  member: {
    conflict:
      "Nothing changed. They were removed already, or they are the last owner: make someone else an owner first. Refresh the page to see the team as it is now.",
    not_found: "That person could not be found. Refresh the page.",
  },
};

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export function orgStaffFlash(params: Record<string, string | string[] | undefined>): { notice: string | null; error: string | null } {
  const shared = readFlash(params);
  const on = one(params.on);
  const code = one(params.error);
  if ((on === "invite" || on === "member") && code && Object.hasOwn(ORG_STAFF_ERRORS[on], code)) {
    return { notice: shared.notice, error: ORG_STAFF_ERRORS[on][code as keyof typeof ERRORS] ?? shared.error };
  }
  return shared;
}
