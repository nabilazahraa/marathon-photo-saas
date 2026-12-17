import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../components/format.ts";
import { first, adminUrl, adminDate, type AdminOverview, type AdminPage, type AdminStaff, type AdminEvent } from "../../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import type { AdminOrganization } from "../../../../../lib/types.ts";
import { load, requireViewer } from "../../../../../server/staff.ts";
import { Overview } from "../../Overview.tsx";
import { EventTable } from "../../EventTable.tsx";

export default async function AdminOrganizationPage({ params, searchParams }: {
  params: Promise<{ organizationId: string }>; searchParams: Promise<SearchParams>;
}) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const id = parseUuid((await params).organizationId);
  if (!id) notFound();
  const query = await searchParams;
  const eventsCursor = parseUuid(first(query.eventsCursor)) ?? undefined;
  const staffCursor = parseUuid(first(query.staffCursor)) ?? undefined;
  const q = first(query.q).trim().slice(0, 100);
  const base = `/v1/admin/organizations/${id}`;
  const [org, overview, events, staff] = await Promise.all([
    load(client.get<AdminOrganization>(`${base}/details`)),
    load(client.get<AdminOverview>(`${base}/overview`)),
    load(client.get<AdminPage<AdminEvent>>("/v1/admin/events", { organizationId: id, q, cursor: eventsCursor })),
    load(client.get<AdminPage<AdminStaff>>(`${base}/staff`, { cursor: staffCursor })),
  ]);
  const path = `/dashboard/admin/organizations/${id}`;
  const page = { q, eventsCursor, staffCursor };
  return <main id="main-content">
    <p><Link href="/dashboard/admin">Platform administration</Link> / Organization</p>
    <h1>{org.name}</h1>
    <dl className="admin-meta">
      <div><dt>Status</dt><dd>{statusLabel(org.status)}</dd></div>
      <div><dt>Address name</dt><dd>{org.slug}</dd></div>
      <div><dt>Created</dt><dd>{adminDate(org.createdAt)} UTC</dd></div>
    </dl>
    <p><Link href={`/dashboard/admin/activity?organizationId=${id}`}>Organization activity</Link>{" · "}
      <Link href={`/dashboard/admin/payouts?organizationId=${id}`}>Balances and payouts</Link></p>
    <Overview data={overview}/>
    <h2>Events</h2>
    <form method="get" className="admin-filters">
      <label>Search this organization&apos;s events<input name="q" type="search" maxLength={100} defaultValue={q}/></label>
      <button type="submit">Search</button><Link href={path}>Clear</Link>
    </form>
    <EventTable items={events.items}/>
    <nav className="admin-pager" aria-label="Organization event pages">
      {eventsCursor && <Link href={adminUrl(path, { ...page, eventsCursor: undefined })}>First event page</Link>}
      {events.nextCursor && <Link href={adminUrl(path, { ...page, eventsCursor: events.nextCursor })}>Next event page</Link>}
    </nav>
    <h2>Staff and invitations</h2>
    <p className="muted">Memberships and account status. Contact information and sign-in identifiers are not shown.</p>
    {staff.items.length ? <div className="table-wrap"><table><thead><tr><th scope="col">Staff member</th><th scope="col">Role</th>
      <th scope="col">Membership</th><th scope="col">Account</th><th scope="col">Added</th></tr></thead>
      <tbody>{staff.items.map(member => <tr key={member.id}>
        <td>{member.displayName || "Staff member"}<small className="admin-block">Membership {member.id}</small></td>
        <td>{statusLabel(member.role)}</td><td>{statusLabel(member.status)}</td><td>{statusLabel(member.userStatus)}</td>
        <td>{adminDate(member.createdAt)} UTC</td>
      </tr>)}</tbody></table></div> : <p className="admin-empty">No staff memberships.</p>}
    <nav className="admin-pager" aria-label="Organization staff pages">
      {staffCursor && <Link href={adminUrl(path, { ...page, staffCursor: undefined })}>First staff page</Link>}
      {staff.nextCursor && <Link href={adminUrl(path, { ...page, staffCursor: staff.nextCursor })}>Next staff page</Link>}
    </nav>
  </main>;
}
