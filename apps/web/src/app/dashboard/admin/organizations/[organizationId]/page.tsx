import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../components/format.ts";
import { first, adminUrl, adminDate, type AdminOverview, type AdminPage, type AdminStaff, type AdminEvent } from "../../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import type { AdminOrganization } from "../../../../../lib/types.ts";
import { load, requireViewer } from "../../../../../server/staff.ts";
import { AdminHead, AdminSection, Counts, MoneySection, StatusTag } from "../../AdminParts.tsx";
import { EventTable } from "../../EventTable.tsx";

/** P6-040 (round 35b): one organization, its money, events and staff. No buttons, so no lime. */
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
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead
        crumb={<><Link className="hm-link" href="/dashboard/admin">Platform admin</Link> / Organization</>}
        title={org.name}
        actions={<>
          <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/admin/activity?organizationId=${id}`}>Organization activity</Link>
          <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/admin/payouts?organizationId=${id}`}>Balances and payouts</Link>
        </>}
      />
      <dl className="hm-ad-met">
        <div><dt>Status</dt><dd><StatusTag status={org.status} /></dd></div>
        <div><dt>Address name</dt><dd>{org.slug}</dd></div>
        <div><dt>Created</dt><dd>{adminDate(org.createdAt)} UTC</dd></div>
      </dl>
      <MoneySection data={overview} id="hm-ad-money" />
      <div className="hm-ad-rv">
        <div className="hm-ad-rv__main">
          <AdminSection id="hm-ad-events" title="Events"
            tools={
              <form method="get" className="hm-ad-find">
                <label className="hm-ad-field hm-ad-field--find"><span>Search this organization&apos;s events</span>
                  <input name="q" type="search" maxLength={100} defaultValue={q} /></label>
                <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Search</button>
                <Link className="hm-link" href={path}>Clear</Link>
              </form>
            }>
            <EventTable items={events.items} caption={`${org.name} events`} />
            <nav className="hm-ad-pager" aria-label="Organization event pages">
              {eventsCursor && <Link className="hm-link" href={adminUrl(path, { ...page, eventsCursor: undefined })}>First event page</Link>}
              {events.nextCursor && <Link className="hm-link" href={adminUrl(path, { ...page, eventsCursor: events.nextCursor })}>Next event page</Link>}
            </nav>
          </AdminSection>
          <AdminSection id="hm-ad-staff" title="Staff and invitations"
            note="Memberships and account status. Contact information and sign-in identifiers are not shown.">
            {staff.items.length ? (
              <div className="hm-ad-wrap">
                <table className="hm-ad-tbl">
                  <caption className="visually-hidden">Staff memberships</caption>
                  <thead><tr><th scope="col">Staff member</th><th scope="col">Role</th>
                    <th scope="col">Membership</th><th scope="col">Account</th><th scope="col">Added</th></tr></thead>
                  <tbody>{staff.items.map((member) => (
                    <tr key={member.id}>
                      <td>{member.displayName || "Staff member"}<span className="hm-ad-meta hm-ad-id">Membership {member.id}</span></td>
                      <td>{statusLabel(member.role)}</td><td>{statusLabel(member.status)}</td><td>{statusLabel(member.userStatus)}</td>
                      <td className="hm-ad-nowrap">{adminDate(member.createdAt)} UTC</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <p className="hm-ad-empty">No staff memberships.</p>}
            <nav className="hm-ad-pager" aria-label="Organization staff pages">
              {staffCursor && <Link className="hm-link" href={adminUrl(path, { ...page, staffCursor: undefined })}>First staff page</Link>}
              {staff.nextCursor && <Link className="hm-link" href={adminUrl(path, { ...page, staffCursor: staff.nextCursor })}>Next staff page</Link>}
            </nav>
          </AdminSection>
        </div>
        <div className="hm-ad-rv__side">
          <section className="hm-ad-side" aria-labelledby="hm-ad-in-org">
            <h2 id="hm-ad-in-org">In this organization</h2>
            <Counts data={overview} scope="organization" />
          </section>
        </div>
      </div>
    </main>
  );
}
