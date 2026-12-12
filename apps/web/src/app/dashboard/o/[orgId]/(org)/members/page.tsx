import ConfirmButton from "../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { statusLabel, statusTone } from "../../../../../../components/format.ts";
import { OrgHeader } from "../../../../../../components/OrgHeader.tsx";
import { invitableRoles, isMembershipRole, isPausedRole, managedRoles, roleLabel } from "../../../../../../lib/roles.ts";
import type { Member, Page } from "../../../../../../lib/types.ts";
import { load, requireOrg } from "../../../../../../server/staff.ts";
import { inviteStaff, updateMember } from "../actions.ts";

export default async function MembersPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { client, org } = await requireOrg((await params).orgId, "staff");
  const members = await load(
    client.get<Page<Member>>(`/v1/organizer/organizations/${org.id}/members`),
  );
  const roles = invitableRoles(org.role);
  const managed = managedRoles(org.role);
  return (
    <>
      <OrgHeader org={org} title="Staff and invitations" />
      <Flash params={await searchParams} />
      <h2 style={{ marginTop: 0 }}>Invite staff</h2>
      <p className="section-note">
        The person signs in with this email address and accepts the invitation under Invitations before getting
        access. Photographers also need to be assigned to an event (the Staff page inside the event).
      </p>
      <form className="field-row" action={inviteStaff} style={{ maxWidth: 640, marginBottom: 8 }}>
        <input type="hidden" name="organizationId" value={org.id} />
        <label>Email address<input type="email" name="email" required maxLength={320} placeholder="name@example.com" /></label>
        <label className="narrow-field">
          Role
          <select name="role" defaultValue="photographer">
            {roles.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}
          </select>
        </label>
        <button type="submit">Send invitation</button>
      </form>

      <h2>Staff</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Member</th><th>Role</th><th>Status</th><th>Change role or remove</th></tr>
          </thead>
          <tbody>
            {members.items.map((member) => {
              const editable =
                member.status !== "revoked" &&
                isMembershipRole(member.role) &&
                managed.includes(member.role);
              return (
                <tr key={member.membershipId}>
                  <td>{member.displayName ?? "—"}<br /><small className="muted">{member.email}</small></td>
                  <td>{isMembershipRole(member.role) ? roleLabel(member.role) : member.role}</td>
                  <td><span className={`badge ${statusTone(member.status)}`}>{statusLabel(member.status)}</span></td>
                  <td>
                    {editable ? (
                      <div className="actions">
                        <form className="inline" action={updateMember}>
                          <input type="hidden" name="organizationId" value={org.id} />
                          <input type="hidden" name="membershipId" value={member.membershipId} />
                          <select name="role" required defaultValue={(roles as readonly string[]).includes(member.role) ? member.role : ""} aria-label="Role">
                            {isMembershipRole(member.role) && isPausedRole(member.role) ? (
                              <option value="" disabled>{roleLabel(member.role)} (no longer offered)</option>
                            ) : null}
                            {roles.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}
                          </select>
                          <button type="submit" className="secondary">Save role</button>
                        </form>
                        <form className="inline" action={updateMember}>
                          <input type="hidden" name="organizationId" value={org.id} />
                          <input type="hidden" name="membershipId" value={member.membershipId} />
                          <input type="hidden" name="intent" value="revoke" />
                          <ConfirmButton className="secondary" confirm={`Remove ${member.email} from this organization? They lose access immediately.`}>Remove access</ConfirmButton>
                        </form>
                      </div>
                    ) : <small className="muted">{member.status === "revoked" ? "Access removed" : "No changes available"}</small>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
