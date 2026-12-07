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
    <main className="narrow" id="main-content">
      {canUseDashboard(viewer) ? <Link className="breadcrumb" href="/dashboard" style={{ marginBottom: 16 }}>← Back to dashboard</Link> : null}
      <h1>Invitations</h1>
      <Flash params={await searchParams} />
      {invitations.length === 0 ? (
        <div className="empty-state compact">
          <h3>No invitations waiting</h3>
          <p>When an organization invites this email address, the invitation appears here.</p>
        </div>
      ) : (
        <p className="muted">Accepting an invitation gives you that role’s access in the organization.</p>
      )}
      {invitations.map((invitation) => (
        <section key={invitation.membershipId} className="card">
          <h2 style={{ marginTop: 0 }}>{invitation.organizationName}</h2>
          <p>You are invited as <strong>{roleLabel(invitation.role)}</strong>.</p>
          <form action={acceptInvitation}>
            <input type="hidden" name="membershipId" value={invitation.membershipId} />
            <input type="hidden" name="invitationRevision" value={invitation.invitationRevision} />
            <button type="submit">Accept invitation</button>
          </form>
        </section>
      ))}
      <div style={{ marginTop: 24 }}><SignOutForm action={signOut} /></div>
    </main>
  );
}
