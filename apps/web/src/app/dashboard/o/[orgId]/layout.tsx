import type { ReactNode } from "react";
import { Tabs } from "../../../../components/Tabs.tsx";
import { organizationNav, roleLabel } from "../../../../lib/roles.ts";
import { requireOrg } from "../../../../server/staff.ts";

export default async function OrganizationLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ orgId: string }>;
}) {
  const { org } = await requireOrg((await params).orgId);
  return (
    <main>
      <p className="muted" style={{ margin: 0 }}>
        {org.name} · {roleLabel(org.role)}
      </p>
      <Tabs label="Organization" items={organizationNav(org.role, `/dashboard/o/${org.id}`)} />
      {children}
    </main>
  );
}
