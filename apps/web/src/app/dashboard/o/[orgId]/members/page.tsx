import { Flash, type SearchParams } from "../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../components/format.ts";
import { invitableRoles, isMembershipRole, roleLabel } from "../../../../../lib/roles.ts";
import type { Member, Page } from "../../../../../lib/types.ts";
import { load, requireOrg } from "../../../../../server/staff.ts";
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
  return (
    <>
      <Flash params={await searchParams} />
      <h2>Staff</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Member</th><th>Role</th><th>Status</th><th>Change</th></tr>
          </thead>
          <tbody>
            {members.items.map((member) => {
              const editable =
                member.status !== "revoked" &&
                isMembershipRole(member.role) &&
                roles.includes(member.role);
              return (
                <tr key={member.membershipId}>
                  <td>{member.displayName ?? "—"}<br /><small className="muted">{member.email}</small></td>
                  <td>{isMembershipRole(member.role) ? roleLabel(member.role) : member.role}</td>
                  <td>{statusLabel(member.status)}</td>
                  <td>
                    {editable ? (
                      <>
                        <form className="inline" action={updateMember}>
                          <input type="hidden" name="organizationId" value={org.id} />
                          <input type="hidden" name="membershipId" value={member.membershipId} />
                          <select name="role" defaultValue={member.role} aria-label="Role">
                            {roles.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}
                          </select>
                          <button type="submit" className="secondary">Change role</button>
                        </form>
                        <form className="inline" action={updateMember}>
                          <input type="hidden" name="organizationId" value={org.id} />
                          <input type="hidden" name="membershipId" value={member.membershipId} />
                          <input type="hidden" name="intent" value="revoke" />
                          <button type="submit" className="secondary">Revoke</button>
                        </form>
                      </>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h2>Invite staff</h2>
      <p className="muted">
        Invitations are recorded as invited memberships. They grant access once invitation
        acceptance is defined with the identity provider.
      </p>
      <form className="inline" action={inviteStaff}>
        <input type="hidden" name="organizationId" value={org.id} />
        <input type="email" name="email" required maxLength={320} placeholder="Email" aria-label="Email" />
        <select name="role" aria-label="Role" defaultValue="photographer">
          {roles.map((role) => <option key={role} value={role}>{roleLabel(role)}</option>)}
        </select>
        <button type="submit">Invite</button>
      </form>
    </>
  );
}
