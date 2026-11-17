import { redirect } from "next/navigation";
import { landingPath } from "../../lib/viewer.ts";
import { requireViewer } from "../../server/staff.ts";

export default async function DashboardHome() {
  const { viewer } = await requireViewer();
  const target = landingPath(viewer);
  if (target) redirect(target);
  return (
    <main>
      <h1>No workspace yet</h1>
      <p className="muted">
        Your account has no active organization membership. Ask an organization owner for an
        invitation.
      </p>
    </main>
  );
}
