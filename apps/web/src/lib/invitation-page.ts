/**
 * P6-038: display helpers for the staff Invitations page (round 34 boards StaffInvitations-dw4l,
 * StaffInvitationsStates-6wzn). Display only: accepting stays in lib/invitations.ts and
 * app/invitations/actions.ts, unchanged.
 */
import type { MembershipRole } from "./roles.ts";

/** What each role gives, in plain words, matching lib/roles.ts roleAllows and the API's rules. */
export const ROLE_GIVES: Record<MembershipRole, string> = {
  owner: "Runs every event and manages the team, owners and admins included.",
  admin: "Runs every event; can’t change owners or admins.",
  billing: "Prices, sales and payouts.",
  photographer: "Uploads to the events they add you to.",
  viewer: "Sees the events they add you to.",
};

/** Up to two initials for the organization tile, from the organization's own name. */
export function organizationInitials(name: string): string {
  const words = name.split(/\s+/).filter((word) => /^[\p{L}\p{N}]/u.test(word));
  const initials = words.slice(0, 2).map((word) => Array.from(word)[0]!.toLocaleUpperCase("en")).join("");
  return initials || "·";
}

/** One lime button per screen: the first Accept is lime, every later one is ink. */
export function acceptButtonClass(index: number): string {
  return index === 0 ? "hm-btn hm-btn--primary" : "hm-btn hm-inv-ink";
}
