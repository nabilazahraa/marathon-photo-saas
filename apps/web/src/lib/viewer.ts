import { ApiError, type ApiClient } from "./api-client.ts";
import { isMembershipRole, type MembershipRole } from "./roles.ts";
import type { OrganizationMembership, Page } from "./types.ts";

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

/**
 * Builds navigation context from the API. Organization roles come from the server-resolved
 * membership list; platform-admin status is whatever the admin route answers (403 means
 * not an admin). Neither result grants rights on its own: every later call is rechecked.
 */
export async function loadViewer(client: ApiClient): Promise<Viewer> {
  const [memberships, platformAdmin] = await Promise.all([
    client.get<{ items: OrganizationMembership[] }>("/v1/organizer/organizations"),
    probePlatformAdmin(client),
  ]);
  const organizations = memberships.items.flatMap((item) =>
    isMembershipRole(item.role)
      ? [{ id: item.organizationId, name: item.organizationName, role: item.role }]
      : [],
  );
  return { platformAdmin, organizations };
}

async function probePlatformAdmin(client: ApiClient): Promise<boolean> {
  try {
    await client.get<Page<unknown>>("/v1/admin/organizations");
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return false;
    throw error;
  }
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
