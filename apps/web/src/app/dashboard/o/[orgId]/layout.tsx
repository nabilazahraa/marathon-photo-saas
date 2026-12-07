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
  return <main id="main-content">{children}</main>;
}
