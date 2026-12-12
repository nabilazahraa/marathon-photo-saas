import type { ReactNode } from "react";
import { Sidebar, WorkspaceSwitcher } from "../../../../../components/Sidebar.tsx";
import { organizationNav } from "../../../../../lib/roles.ts";
import { requireOrg } from "../../../../../server/staff.ts";

/** P6-008: organization-level pages (events list, staff, payouts) with the workspace sidebar. */
export default async function OrganizationPagesLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ orgId: string }>;
}) {
  const { viewer, org } = await requireOrg((await params).orgId);
  return (
    <>
      <Sidebar
        label="Organization"
        top={<WorkspaceSwitcher viewer={viewer} current={org} />}
        groups={[{ label: null, items: organizationNav(org.role, `/dashboard/o/${org.id}`) }]}
      />
      <main id="main-content" className="app-main">{children}</main>
    </>
  );
}
