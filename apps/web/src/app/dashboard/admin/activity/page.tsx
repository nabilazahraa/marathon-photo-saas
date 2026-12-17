import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { first, adminDate, adminUrl, type AdminPage, type AdminActivity } from "../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import type { AdminOrganization, Page } from "../../../../lib/types.ts";
import { load, requireViewer } from "../../../../server/staff.ts";

export default async function AdminActivityPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const organizationId = parseUuid(first(params.organizationId)) ?? undefined;
  const eventId = parseUuid(first(params.eventId)) ?? undefined;
  const cursor = first(params.cursor).slice(0, 100) || undefined;
  const [data, orgs] = await Promise.all([
    load(client.get<AdminPage<AdminActivity>>("/v1/admin/activity", { organizationId, eventId, cursor })),
    load(client.get<Page<AdminOrganization>>("/v1/admin/organizations")),
  ]);
  const names = new Map(orgs.items.map(o => [o.id, o.name]));
  const filters = { organizationId, eventId };
  return <main id="main-content"><p className="muted">Platform administration</p><h1>Activity</h1>
    <p>Organization and platform actions, newest first. Shows action names, resource references and times.</p>
    <form method="get" className="admin-filters">
      <label>Organization<select name="organizationId" defaultValue={organizationId ?? ""}>
        <option value="">All organizations</option>{orgs.items.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select></label>
      <label>Event ID (optional)<input name="eventId" defaultValue={eventId} pattern="[0-9a-fA-F-]{36}"/></label>
      <button type="submit">Apply filters</button><Link href="/dashboard/admin/activity">Clear</Link>
    </form>
    {data.items.length ? <div className="table-wrap"><table>
      <caption className="sr-only">Audited platform and organization activity</caption>
      <thead><tr><th scope="col">When (UTC)</th><th scope="col">Organization</th><th scope="col">Action</th><th scope="col">Resource</th></tr></thead>
      <tbody>{data.items.map(row => <tr key={row.id}>
        <td>{adminDate(row.occurredAt)}</td>
        <td>{row.organizationId ? <Link href={`/dashboard/admin/organizations/${row.organizationId}`}>{names.get(row.organizationId) ?? row.organizationId}</Link> : "Platform"}</td>
        <td>{row.action}</td><td>{row.eventId ? <Link href={`/dashboard/admin/events/${row.eventId}`}>{row.resourceType.replaceAll("_", " ")}</Link> : row.resourceType.replaceAll("_", " ")}
          {row.resourceId && <small className="admin-block">{row.resourceId}</small>}</td>
      </tr>)}</tbody>
    </table></div> : <p className="admin-empty">No activity matches these filters.</p>}
    <nav className="admin-pager" aria-label="Activity pages">
      {cursor && <Link href={adminUrl("/dashboard/admin/activity", filters)}>Newest activity</Link>}
      {data.nextCursor && <Link href={adminUrl("/dashboard/admin/activity", { ...filters, cursor: data.nextCursor })}>Older activity</Link>}
    </nav>
  </main>;
}
