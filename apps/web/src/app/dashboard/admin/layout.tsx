import { notFound } from "next/navigation";
import type { ReactNode } from "react";
import { StaffTopbar } from "../../../components/StaffTopbar.tsx";
import { requireViewer } from "../../../server/staff.ts";
import { AdminNav } from "./Overview.tsx";
import "./admin.css";

export default async function AdminLayout({ children }: { children: ReactNode }) {
  const { viewer } = await requireViewer();
  // P6-013: refuse non-admins here, outside admin/loading.tsx, so the refusal stays a 404
  // instead of streaming after the skeleton. Every admin page still checks for itself.
  if (!viewer.platformAdmin) notFound();
  return (
    <>
      <StaffTopbar viewer={viewer} />
      <AdminNav />
      {children}
    </>
  );
}
