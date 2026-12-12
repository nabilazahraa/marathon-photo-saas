import type { ReactNode } from "react";
import { requireOrg } from "../../../../server/staff.ts";

export default async function OrganizationLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ orgId: string }>;
}) {
  // Refuses anyone without a resolved membership before any page below renders.
  await requireOrg((await params).orgId);
  // P6-008: the (org) group and the event layout each add their sidebar and <main>.
  return <div className="app-shell">{children}</div>;
}
