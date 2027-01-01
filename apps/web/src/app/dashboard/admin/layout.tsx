import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import { Sidebar } from "../../../components/Sidebar.tsx";
import { ADMIN_NAV } from "../../../lib/admin-portal.ts";
import { approvalCount } from "../../../server/approvals.ts";
import { requireViewer } from "../../../server/staff.ts";
import { AdminSwitcher } from "./AdminSwitcher.tsx";
import "./admin.css";

/** P6-040 (round 35): the round 13 ink sidebar as a "Platform admin" workspace. */
export default async function AdminLayout({ children }: { children: ReactNode }) {
  const { viewer } = await requireViewer();
  // P6-013: refuse non-admins here, outside admin/loading.tsx, so the refusal stays a 404
  // instead of streaming after the skeleton. Every admin page still checks for itself.
  if (!viewer.platformAdmin) notFound();
  const waiting = await approvalCount();
  const items = ADMIN_NAV.map((item) => (item.href.endsWith("/approvals") ? { ...item, waiting } : item));
  return (
    <div className="app-shell">
      <Sidebar
        label="Platform administration"
        top={<AdminSwitcher viewer={viewer} />}
        groups={[{ label: null, items }]}
      />
      {children}
    </div>
  );
}
