import type { ReactNode } from "react";
import { StaffTopbar } from "../../../components/StaffTopbar.tsx";
import { requireViewer } from "../../../server/staff.ts";

export default async function AdminLayout({ children }: { children: ReactNode }) {
  const { viewer } = await requireViewer();
  return (
    <>
      <StaffTopbar viewer={viewer} />
      {children}
    </>
  );
}
