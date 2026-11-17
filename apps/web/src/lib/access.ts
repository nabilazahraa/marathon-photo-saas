import { parseUuid } from "./ids.ts";
import { roleAllows, type Capability } from "./roles.ts";
import { selectOrganization, type Viewer, type ViewerOrganization } from "./viewer.ts";

export type AccessDecision =
  | { ok: true; org: ViewerOrganization; eventId: string | null }
  | { ok: false; reason: "not_member" | "role_denied" | "bad_id" };

/**
 * Decides, before any API call, whether a dashboard page may load. A photographer opening a
 * roster URL is refused here, so the dashboard never requests roster or commerce data for
 * that role. The API still rechecks role, assignment and tenant on every call.
 */
export function decideAccess(
  viewer: Viewer,
  orgParam: unknown,
  eventParam: unknown,
  capability: Capability,
): AccessDecision {
  const orgId = parseUuid(orgParam);
  if (!orgId) return { ok: false, reason: "bad_id" };
  let eventId: string | null = null;
  if (eventParam !== undefined) {
    eventId = parseUuid(eventParam);
    if (!eventId) return { ok: false, reason: "bad_id" };
  }
  const org = selectOrganization(viewer, orgId);
  if (!org) return { ok: false, reason: "not_member" };
  if (!roleAllows(org.role, capability)) return { ok: false, reason: "role_denied" };
  return { ok: true, org, eventId };
}
