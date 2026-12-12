/**
 * Role-aware navigation. This mirrors the API's capability rules so the dashboard never
 * offers (or calls) a route a role cannot use. The API remains the authority: it rechecks
 * membership, event assignment and tenant scope on every request.
 */

export const MEMBERSHIP_ROLES = ["owner", "admin", "billing", "photographer", "viewer"] as const;
export type MembershipRole = (typeof MEMBERSHIP_ROLES)[number];

export const EVENT_ROLES = ["manager", "editor", "photographer", "viewer"] as const;
export type EventRole = (typeof EVENT_ROLES)[number];

/** Capabilities as named by the API's authorize_event. */
export type Capability = "metadata" | "manage" | "staff" | "roster" | "billing" | "upload" | "review";

export function isMembershipRole(value: unknown): value is MembershipRole {
  return typeof value === "string" && (MEMBERSHIP_ROLES as readonly string[]).includes(value);
}

/**
 * Whether a role may attempt a capability at all. For non-admin roles the API also
 * requires an active event assignment; that check stays server-side.
 */
export function roleAllows(role: MembershipRole, capability: Capability): boolean {
  // P4-009: owners and admins upload to any event; photographers only to assigned events.
  if (capability === "upload") return role === "owner" || role === "admin" || role === "photographer";
  if (role === "owner" || role === "admin") return true;
  switch (capability) {
    case "metadata":
      return true;
    case "billing":
      return role === "billing";
    case "manage":
    case "staff":
    case "roster":
    case "review":
      return false;
  }
}

/** P4-009: the upload page's window control, shown only to roles that may change it. */
export function uploadWindowControl(
  role: MembershipRole,
  open: boolean,
): { intent: "open" | "close"; label: string } | null {
  if (!roleAllows(role, "manage")) return null;
  return open ? { intent: "close", label: "Close upload window" } : { intent: "open", label: "Open upload window" };
}

export interface NavItem {
  href: string;
  label: string;
}

export interface NavGroup {
  /** Null for the ungrouped first entry (an event's Overview). */
  label: string | null;
  items: NavItem[];
}

export function organizationNav(role: MembershipRole, orgBase: string): NavItem[] {
  const items: NavItem[] = [
    { href: orgBase, label: role === "photographer" ? "Assigned events" : "Events" },
  ];
  if (roleAllows(role, "staff")) items.push({ href: `${orgBase}/members`, label: "Staff and invitations" });
  if (roleAllows(role, "billing")) items.push({ href: `${orgBase}/payouts`, label: "Payouts" });
  return items;
}

/** P6-008: the event sidebar, grouped as set up, photos, selling and privacy. Empty groups are left out. */
export function eventNavGroups(role: MembershipRole, eventBase: string): NavGroup[] {
  const can = (capability: Capability) => roleAllows(role, capability);
  const pick = (entries: [Capability, string, string][]): NavItem[] =>
    entries.filter(([capability]) => can(capability)).map(([, path, label]) => ({ href: `${eventBase}/${path}`, label }));
  const groups: NavGroup[] = [
    { label: null, items: [{ href: eventBase, label: "Overview" }] },
    {
      label: "Set up",
      items: pick([
        ["manage", "details", "Details and branding"],
        ["manage", "races", "Races and checkpoints"],
        ["roster", "roster", "Roster"],
        ["staff", "staff", "Staff"],
      ]),
    },
    {
      label: "Photos",
      items: pick([
        ["upload", "upload", "Upload"],
        ["review", "photos", "Photo library"],
        ["review", "review", "Bib match review"],
      ]),
    },
    {
      label: "Selling",
      items: pick([
        ["billing", "pricing", "Prices and usage"],
        ["billing", "gallery-mode", "Gallery mode"],
        ["billing", "sales", "Sales and refunds"],
        ["billing", "coupons", "Coupons"],
      ]),
    },
    { label: "Privacy", items: pick([["manage", "face-search", "Face search"]]) },
  ];
  return groups.filter((group) => group.items.length > 0);
}

export function eventNav(role: MembershipRole, eventBase: string): NavItem[] {
  return eventNavGroups(role, eventBase).flatMap((group) => group.items);
}

/**
 * Roles the dashboard does not offer for new invitations or role changes for now (owner
 * decision, 12 December 2026). Existing members keep these roles; the API still accepts them.
 */
export const PAUSED_ROLES: readonly MembershipRole[] = ["billing", "viewer"];

export function isPausedRole(role: MembershipRole): boolean {
  return PAUSED_ROLES.includes(role);
}

/** Owners manage anyone; admins cannot grant or change owner or admin (API rule, P2-008). */
export function managedRoles(actor: MembershipRole): MembershipRole[] {
  if (actor === "owner") return [...MEMBERSHIP_ROLES];
  if (actor === "admin") return ["billing", "photographer", "viewer"];
  return [];
}

/** Roles the actor may grant now: managed roles without the paused ones. */
export function invitableRoles(actor: MembershipRole): MembershipRole[] {
  return managedRoles(actor).filter((role) => !isPausedRole(role));
}

/** Roles the dashboard sends when inviting or changing a role. */
export const GRANTABLE_ROLES = MEMBERSHIP_ROLES.filter((role) => !PAUSED_ROLES.includes(role));

export function roleLabel(role: MembershipRole): string {
  return {
    owner: "Owner",
    admin: "Admin",
    billing: "Billing",
    photographer: "Photographer",
    viewer: "Viewer",
  }[role];
}
