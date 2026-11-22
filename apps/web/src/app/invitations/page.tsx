import Link from "next/link";
import { Flash, type SearchParams } from "../../components/Flash.tsx";
import SignOutForm from "../../components/SignOutForm.tsx";
import { loadInvitations } from "../../lib/invitations.ts";
import { roleLabel } from "../../lib/roles.ts";
import { canUseDashboard, loadViewer } from "../../lib/viewer.ts";
import { signOut } from "../../server/auth-actions.ts";
import { load, staffClient } from "../../server/staff.ts";
import { acceptInvitation } from "./actions.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Organization invitations · Marathon Photo", robots: { index: false } };

export default async function InvitationsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const client = await staffClient();
  const [viewer, invitations] = await load(Promise.all([loadViewer(client), loadInvitations(client)]));
  return (
    <main className="narrow">
      <h1>Organization invitations</h1>
      <Flash params={await searchParams} />
      <p>Review each organization and role. Accepting grants that membership’s permissions.</p>
      {invitations.length === 0 ? <p>No invitations are available to accept.</p> : null}
      {invitations.map((invitation) => (
        <section key={invitation.membershipId} className="card">
          <h2>{invitation.organizationName}</h2>
          <p>Invited role: {roleLabel(invitation.role)}</p>
          <form action={acceptInvitation}>
            <input type="hidden" name="membershipId" value={invitation.membershipId} />
            <input type="hidden" name="invitationRevision" value={invitation.invitationRevision} />
            <button type="submit">Accept invitation</button>
          </form>
        </section>
      ))}
      {canUseDashboard(viewer) ? <p><Link href="/dashboard">Open dashboard</Link></p> : null}
      <SignOutForm action={signOut} />
    </main>
  );
}
