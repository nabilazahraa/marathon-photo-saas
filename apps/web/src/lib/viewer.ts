import type { ApiClient } from "./api-client.ts";
import { isMembershipRole, type MembershipRole } from "./roles.ts";
import type { OrganizationMembership } from "./types.ts";

export interface ViewerOrganization {
  id: string;
  name: string;
  role: MembershipRole;
}

export interface Viewer {
  platformAdmin: boolean;
  organizations: ViewerOrganization[];
}

export function canUseDashboard(viewer: Viewer): boolean {
  return viewer.platformAdmin || viewer.organizations.length > 0;
}

/** P6-014: the API's single "who am I" answer (GET /v1/organizer/viewer). */
interface StaffViewerResponse {
  platformAdmin: boolean;
  organizations: OrganizationMembership[];
}

/**
 * Builds navigation context from one API call (P6-014; it replaced a membership read plus an
 * admin-route probe). Organization roles come from the server-resolved membership list and
 * platform-admin status from the server's own admin check. Neither result grants rights on its
 * own: every later call is rechecked by the API.
 */
export async function loadViewer(client: ApiClient): Promise<Viewer> {
  const viewer = await client.get<StaffViewerResponse>("/v1/organizer/viewer");
  const memberships = Array.isArray(viewer.organizations) ? viewer.organizations : [];
  const organizations = memberships.flatMap((item) =>
    isMembershipRole(item.role)
      ? [{ id: item.organizationId, name: item.organizationName, role: item.role }]
      : [],
  );
  return { platformAdmin: viewer.platformAdmin === true, organizations };
}

/** The URL's organization is only a selector; it must match a resolved membership. */
export function selectOrganization(viewer: Viewer, organizationId: string | null) {
  return viewer.organizations.find((org) => org.id === organizationId) ?? null;
}

export function landingPath(viewer: Viewer): string | null {
  const first = viewer.organizations[0];
  if (first) return `/dashboard/o/${first.id}`;
  if (viewer.platformAdmin) return "/dashboard/admin";
  return null;
}
