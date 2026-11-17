import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../../../components/format.ts";
import { EVENT_ROLES } from "../../../../../../../lib/roles.ts";
import type { Member, Page, StaffAssignment } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { assignStaff } from "../actions.ts";

export default async function EventStaffPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "staff");
  const [assignments, members] = await Promise.all([
    load(client.get<Page<StaffAssignment>>(`/v1/organizer/events/${event.id}/staff`)),
    load(client.get<Page<Member>>(`/v1/organizer/organizations/${org.id}/members`)),
  ]);
  const byMember = new Map(assignments.items.map((a) => [a.membershipId, a]));
  const assignable = members.items.filter(
    (m) => m.status === "active" && m.role !== "owner" && m.role !== "admin",
  );
  return (
    <>
      <Flash params={await searchParams} />
      <h2>Event staff</h2>
      <p className="muted">
        Owners and admins can always work on every event. Other members need an assignment.
        Photographer members can only take the photographer event role.
      </p>
      {assignable.length === 0 ? <p className="muted">No assignable members.</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Member</th><th>Assignment</th><th>Change</th></tr></thead>
            <tbody>
              {assignable.map((m) => {
                const current = byMember.get(m.membershipId);
                const roles = m.role === "photographer" ? ["photographer"] : EVENT_ROLES.filter((r) => r !== "photographer");
                return (
                  <tr key={m.membershipId}>
                    <td>{m.displayName ?? "—"}<br /><small className="muted">{m.email} · {m.role}</small></td>
                    <td>{current ? `${current.eventRole} (${statusLabel(current.status)})` : "Not assigned"}</td>
                    <td>
                      <form className="inline" action={assignStaff}>
                        <input type="hidden" name="organizationId" value={org.id} />
                        <input type="hidden" name="eventId" value={event.id} />
                        <input type="hidden" name="membershipId" value={m.membershipId} />
                        <select name="eventRole" defaultValue={current?.eventRole ?? roles[0]} aria-label="Event role">
                          {roles.map((r) => <option key={r} value={r}>{r}</option>)}
                        </select>
                        <button type="submit" name="status" value="active">Assign</button>
                        {current?.status === "active" ? (
                          <button type="submit" name="status" value="revoked" className="secondary">Revoke</button>
                        ) : null}
                      </form>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
