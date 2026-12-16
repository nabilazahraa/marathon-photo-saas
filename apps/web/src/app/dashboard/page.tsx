import Link from "next/link";
import { redirect } from "next/navigation";
import { StaffTopbar } from "../../components/StaffTopbar.tsx";
import { landingPath } from "../../lib/viewer.ts";
import { requireViewer } from "../../server/staff.ts";

export default async function DashboardHome() {
  const { viewer } = await requireViewer();
  const target = landingPath(viewer);
  if (target) redirect(target);
  return (
    <>
      <StaffTopbar viewer={viewer} />
      <main id="main-content" className="hm hm-state-page">
        <div className="hm-state">
          <h1>No workspace yet</h1>
          <p>
            Your account has no active organization membership. If an owner has invited you, accept
            the invitation to get access.
          </p>
          <Link className="hm-btn hm-btn--secondary hm-btn--small" href="/invitations">Check invitations</Link>
        </div>
      </main>
    </>
  );
}
