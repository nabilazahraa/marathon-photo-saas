import { parseUuid } from "./ids.ts";
import { ERRORS, readFlash } from "./notices.ts";
import { isMembershipRole, roleLabel } from "./roles.ts";
import type { Member, StaffAssignment } from "./types.ts";

/**
 * P6-024 (round 20): the event Staff page, worked out from the API's rules (auth.py
 * authorize_event, routers/staff.py assign_event_staff, routers/uploads.py _uploader):
 *
 * - Owners and admins can do everything on every event, without being added.
 * - Anyone else needs an active assignment, and an active membership (invited people get
 *   access once they accept).
 * - Photographers are assigned with the photographer event role (the API refuses any other),
 *   and with it can upload while the upload window is open. Nobody else on an event uploads.
 * - Billing members on the event run prices, gallery mode, coupons, refunds, payment settings
 *   and sales, whatever their event role.
 * - Everyone on the event can see it. Manager, editor and viewer give the same access, so
 *   everyone who is not a photographer is added as "viewer".
 */

export type Ability = "upload" | "sell" | "see";
/** The two event roles the page sends: photographers get theirs, everyone else "viewer". */
export const STAFF_EVENT_ROLES = ["photographer", "viewer"] as const;
export type StaffEventRole = (typeof STAFF_EVENT_ROLES)[number];

export const ABILITY_LABEL: Record<Ability, string> = {
  upload: "Upload photos",
  sell: "Run prices and sales",
  see: "See the event",
};

export interface StaffPerson {
  membershipId: string;
  name: string;
  /** Shown under the name; null when the name already is the email. */
  email: string | null;
  role: string;
  roleLabel: string;
  invited: boolean;
  abilities: Ability[];
  eventRole: StaffEventRole;
}

export interface Candidate extends StaffPerson {
  /** They had an assignment here that was removed. */
  wasOn: boolean;
}

export interface CandidateGroup {
  key: "photographer" | "billing" | "viewer";
  label: string;
  people: Candidate[];
}

export interface StaffView {
  onEvent: StaffPerson[];
  /** Active owners and admins: always on every event. */
  admins: StaffPerson[];
  groups: CandidateGroup[];
  /** "pick" when someone can be added, "none" when the organization has nobody to add,
   * "all" when everyone who could be added already is. */
  picker: "pick" | "none" | "all";
}

const ALWAYS = new Set(["owner", "admin"]);

export function personName(member: Pick<Member, "displayName" | "email">): string {
  return member.displayName?.trim() || member.email;
}

export function abilitiesFor(role: string): Ability[] {
  if (role === "photographer") return ["upload", "see"];
  if (role === "billing") return ["sell", "see"];
  return ["see"];
}

export function eventRoleFor(role: string): StaffEventRole {
  return role === "photographer" ? "photographer" : "viewer";
}

function person(member: Member): StaffPerson {
  const name = personName(member);
  return {
    membershipId: member.membershipId,
    name,
    email: name === member.email ? null : member.email,
    role: member.role,
    roleLabel: isMembershipRole(member.role) ? roleLabel(member.role) : member.role,
    invited: member.status === "invited",
    abilities: abilitiesFor(member.role),
    eventRole: eventRoleFor(member.role),
  };
}

const byName = (a: StaffPerson, b: StaffPerson) => a.name.localeCompare(b.name, "en-GB");
const GROUP_ORDER: Record<string, number> = { photographer: 0, billing: 1 };
/** Photographers first, then billing, then everyone else; by name within each. */
const byGroup = (a: StaffPerson, b: StaffPerson) => (GROUP_ORDER[a.role] ?? 2) - (GROUP_ORDER[b.role] ?? 2) || byName(a, b);

export function staffView(members: readonly Member[], assignments: readonly StaffAssignment[]): StaffView {
  const active = new Set(assignments.filter((a) => a.status === "active").map((a) => a.membershipId));
  const removed = new Set(assignments.filter((a) => a.status !== "active").map((a) => a.membershipId));
  // Removed members have no access; their old assignments were revoked with them.
  const current = members.filter((m) => m.status === "active" || m.status === "invited");
  const admins = current.filter((m) => m.status === "active" && ALWAYS.has(m.role)).map(person);
  const others = current.filter((m) => !ALWAYS.has(m.role));
  const onEvent = others.filter((m) => active.has(m.membershipId)).map(person).sort(byGroup);
  const left = others
    .filter((m) => !active.has(m.membershipId))
    .map((m): Candidate => ({ ...person(m), wasOn: removed.has(m.membershipId) }))
    .sort(byName);
  const groups: CandidateGroup[] = [
    { key: "photographer" as const, label: "Photographers: can upload photos", people: left.filter((c) => c.role === "photographer") },
    { key: "billing" as const, label: "Billing: can run prices and sales", people: left.filter((c) => c.role === "billing") },
    {
      key: "viewer" as const,
      label: "Viewers: can see the event",
      people: left.filter((c) => c.role !== "photographer" && c.role !== "billing"),
    },
  ].filter((group) => group.people.length > 0);
  const picker = left.length > 0 ? "pick" : others.length === 0 ? "none" : "all";
  return { onEvent, admins, groups, picker };
}

export function optionLabel(candidate: Candidate): string {
  const who = candidate.email ? `${candidate.name} (${candidate.email})` : candidate.name;
  if (candidate.invited) return `${who}, invitation not accepted`;
  return candidate.wasOn ? `${who}, was on this event` : who;
}

/** The picker's value: the event role the page saw for the person, then their membership. */
export function personValue(person: Pick<StaffPerson, "eventRole" | "membershipId">): string {
  return `${person.eventRole}:${person.membershipId}`;
}

export function parsePerson(value: unknown): { eventRole: StaffEventRole; membershipId: string } | null {
  if (typeof value !== "string") return null;
  const at = value.indexOf(":");
  const eventRole = value.slice(0, at);
  const membershipId = parseUuid(value.slice(at + 1));
  if (at < 0 || !membershipId || !(STAFF_EVENT_ROLES as readonly string[]).includes(eventRole)) return null;
  return { eventRole: eventRole as StaffEventRole, membershipId };
}

/** "A", "A and B", "A, B and C"; past `max` names, "A, B, C, D and 3 more". */
export function nameList(names: readonly string[], max = 4): string {
  const shown = names.length > max ? names.slice(0, max) : [...names];
  const rest = names.length - shown.length;
  if (rest > 0) shown.push(`${rest} more`);
  if (shown.length <= 1) return shown.join("");
  return `${shown.slice(0, -1).join(", ")} and ${shown[shown.length - 1]}`;
}

/** "your 2 owners and admins", or "your owner" / "your admin" when there is one. */
export function adminsPhrase(admins: readonly Pick<StaffPerson, "role">[]): string {
  if (admins.length === 1) return `your ${admins[0]!.role === "owner" ? "owner" : "admin"}`;
  return `your ${admins.length} owners and admins`;
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export interface LedgerRow {
  key: "upload" | "sell" | "see" | "change";
  n: number;
  what: string;
  then: string;
  sub: string | null;
  warn: boolean;
  /** The upload line's window note: open, closed, or not loaded (left out). */
  window: "open" | "closed" | null;
}

/**
 * Who can do what here. Only people whose membership is active count: an invited person gets
 * nothing until they accept. `windowOpen` is null when the upload window could not be read.
 */
export function ledger(view: Pick<StaffView, "onEvent" | "admins">, windowOpen: boolean | null): LedgerRow[] {
  const active = view.onEvent.filter((p) => !p.invited);
  const names = (people: StaffPerson[]) => nameList(people.map((p) => p.name));
  const theAdmins = adminsPhrase(view.admins);
  const k = view.admins.length;
  const uploaders = active.filter((p) => p.abilities.includes("upload"));
  const sellers = active.filter((p) => p.abilities.includes("sell"));
  const onlySee = active.filter((p) => !p.abilities.includes("upload") && !p.abilities.includes("sell"));
  const window = windowOpen === null ? null : windowOpen ? "open" : "closed";
  const see =
    active.length === 0
      ? capital(theAdmins)
      : onlySee.length === 0
        ? "Everyone above"
        : uploaders.length + sellers.length > 0
          ? `Everyone above, plus ${names(onlySee)}`
          : `${names(onlySee)}, plus ${theAdmins}`;
  return [
    {
      key: "upload",
      n: uploaders.length + k,
      what: ABILITY_LABEL.upload,
      then:
        uploaders.length > 0
          ? `${names(uploaders)}, plus ${theAdmins}`
          : `Only ${theAdmins}. Add photographers below so they can upload.`,
      sub: null,
      warn: uploaders.length === 0 || window === "closed",
      window,
    },
    {
      key: "sell",
      n: sellers.length + k,
      what: ABILITY_LABEL.sell,
      then: sellers.length > 0 ? `${names(sellers)}, plus ${theAdmins}` : capital(theAdmins),
      sub: "Prices, gallery mode, coupons, refunds and payment settings",
      warn: false,
      window: null,
    },
    { key: "see", n: active.length + k, what: ABILITY_LABEL.see, then: see, sub: null, warn: false, window: null },
    {
      key: "change",
      n: k,
      what: "Change the event",
      then: `${nameList(view.admins.map((a) => `${a.name} (${a.role === "owner" ? "owner" : "admin"})`))}, on every event`,
      sub: "Details, races, roster, matches and staff",
      warn: false,
      window: null,
    },
  ];
}

/** What the Remove box says the person loses (checked against the API and the worker). */
export function removeCopy(person: StaffPerson): { title: string; body: string; points: string[] } {
  const title = `Remove ${person.name} from this event?`;
  const again = "You can add them again later.";
  if (person.invited) {
    return { title, body: "They will not get access to this event when they accept their invitation.", points: [again] };
  }
  if (person.role === "photographer") {
    return {
      title,
      body: "They can no longer upload photos to this event or see it.",
      points: [
        // routers/uploads.py checks the assignment on every part and completion.
        "Uploads they started and have not finished stop.",
        // The worker rejects validation jobs whose uploader lost access (authority_revoked).
        "Photos already in the photo library stay. Photos still being checked are dropped.",
        again,
      ],
    };
  }
  if (person.role === "billing") {
    return {
      title,
      body: "They can no longer change this event’s prices, coupons or refunds, or see its sales or the event.",
      points: [again],
    };
  }
  return { title, body: "They can no longer see this event.", points: [again] };
}

/** The page's own wording for the shared error codes the staff actions return. */
export const STAFF_ERRORS: Partial<Record<keyof typeof ERRORS, string>> = {
  conflict: "This person was removed from your organization, so they can’t be added. Invite them again from Staff and invitations.",
  stale: "Their role changed since the page loaded, so nothing was saved. Refresh the page and try again.",
  forbidden: "You don’t have access to change this event’s staff.",
  not_found: "That person or event could not be found. Refresh the page.",
  unavailable: "Something went wrong. Try again.",
};

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/**
 * The status line after adding or removing someone. Only a membership id travels in the
 * address; the name comes from the members the page loaded, so nothing typed is reflected.
 */
export function staffFlash(
  params: Record<string, string | string[] | undefined>,
  members: readonly Member[],
): { notice: string | null; error: string | null; added: string | null } {
  const shared = readFlash(params);
  const code = one(params.error);
  const error = code && Object.hasOwn(STAFF_ERRORS, code) ? STAFF_ERRORS[code as keyof typeof ERRORS]! : shared.error;
  if (one(params.notice) !== "saved") return { notice: shared.notice, error, added: null };
  const added = parseUuid(one(params.added));
  const removed = parseUuid(one(params.removed));
  const found = members.find((m) => m.membershipId === (added ?? removed));
  if (!found) return { notice: shared.notice, error, added: null };
  const name = personName(found);
  if (removed && !added) return { notice: `${name} removed from this event.`, error, added: null };
  const role = found.role;
  let notice: string;
  if (found.status === "invited") {
    const can = role === "photographer" ? "upload photos" : role === "billing" ? "run prices and sales" : "see the event";
    notice = `${name} added. They can ${can} here once they accept their invitation.`;
  } else if (role === "photographer") {
    notice = `${name} added. They can upload photos to this event while the upload window is open.`;
  } else if (role === "billing") {
    notice = `${name} added. They can run this event’s prices and sales.`;
  } else {
    notice = `${name} added. They can see this event.`;
  }
  return { notice, error, added };
}
