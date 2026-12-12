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

export function organizationNav(role: MembershipRole, orgBase: string): NavItem[] {
  const items: NavItem[] = [
    { href: orgBase, label: role === "photographer" ? "Assigned events" : "Events" },
  ];
  if (roleAllows(role, "staff")) items.push({ href: `${orgBase}/members`, label: "Staff" });
  if (roleAllows(role, "billing")) items.push({ href: `${orgBase}/payouts`, label: "Payouts" });
  return items;
}

export function eventNav(role: MembershipRole, eventBase: string): NavItem[] {
  const items: NavItem[] = [{ href: eventBase, label: "Overview" }];
  if (roleAllows(role, "upload")) items.push({ href: `${eventBase}/upload`, label: "Upload" });
  if (roleAllows(role, "review")) {
    items.push({ href: `${eventBase}/photos`, label: "Photos" });
    items.push({ href: `${eventBase}/review`, label: "Match review" });
  }
  if (roleAllows(role, "roster")) items.push({ href: `${eventBase}/roster`, label: "Roster" });
  if (roleAllows(role, "staff")) items.push({ href: `${eventBase}/staff`, label: "Event staff" });
  if (roleAllows(role, "manage")) items.push({ href: `${eventBase}/face-search`, label: "Face search" });
  if (roleAllows(role, "billing")) {
    items.push({ href: `${eventBase}/pricing`, label: "Pricing and usage" });
    items.push({ href: `${eventBase}/gallery-mode`, label: "Gallery mode" });
    items.push({ href: `${eventBase}/sales`, label: "Sales" });
    items.push({ href: `${eventBase}/coupons`, label: "Coupons" });
  }
  return items;
}

/** Owners invite anyone; admins cannot grant owner or admin (API rule, P2-008). */
export function invitableRoles(actor: MembershipRole): MembershipRole[] {
  if (actor === "owner") return [...MEMBERSHIP_ROLES];
  if (actor === "admin") return ["billing", "photographer", "viewer"];
  return [];
}

export function roleLabel(role: MembershipRole): string {
  return {
    owner: "Owner",
    admin: "Admin",
    billing: "Billing",
    photographer: "Photographer",
    viewer: "Viewer",
  }[role];
}
