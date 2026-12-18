import type { ReactNode } from "react";
import { requireViewer } from "../../server/staff.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Dashboard · Fotosho", robots: { index: false } };

/**
 * P6-008: organization pages draw their own sidebar shell, and platform admin too (P6-040);
 * the no-workspace page keeps the top bar (StaffTopbar).
 */
export default async function DashboardLayout({ children }: { children: ReactNode }) {
  await requireViewer();
  return (
    <>
      <a className="skip-link" href="#main-content">Skip to content</a>
      {children}
    </>
  );
}
