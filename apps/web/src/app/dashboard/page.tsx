import Link from "next/link";
import { redirect } from "next/navigation";
import { landingPath } from "../../lib/viewer.ts";
import { requireViewer } from "../../server/staff.ts";

export default async function DashboardHome() {
  const { viewer } = await requireViewer();
  const target = landingPath(viewer);
  if (target) redirect(target);
  return (
    <main id="main-content">
      <div className="empty-state">
        <h3>No workspace yet</h3>
        <p>
          Your account has no active organization membership. If an owner has invited you, accept
          the invitation to get access.
        </p>
        <Link className="button" href="/invitations">Check invitations</Link>
      </div>
    </main>
  );
}
