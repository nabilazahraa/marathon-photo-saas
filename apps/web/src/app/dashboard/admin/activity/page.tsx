import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { first, adminDate, adminUrl, type AdminPage, type AdminActivity } from "../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import type { AdminOrganization, Page } from "../../../../lib/types.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { AdminHead } from "../AdminParts.tsx";

/** P6-040 (round 35e): audited actions, newest first, in their own scroll pane. Resource ids show
 * only where the API returns one; "Platform" only where a row has no organization. */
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
  const names = new Map(orgs.items.map((o) => [o.id, o.name]));
  const filters = { organizationId, eventId };
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="Activity"
        lede="Organization and platform actions, newest first. Shows action names, resource references and times." />
      <section className="hm-ad-sec" aria-label="Activity">
        <form method="get" className="hm-ad-find">
          <label className="hm-ad-field"><span>Organization</span>
            <select name="organizationId" defaultValue={organizationId ?? ""}>
              <option value="">All organizations</option>{orgs.items.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select></label>
          <label className="hm-ad-field hm-ad-field--find"><span>Event ID (optional)</span>
            <input name="eventId" defaultValue={eventId} pattern="[0-9a-fA-F-]{36}" /></label>
          <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Apply filters</button>
          <Link className="hm-link" href="/dashboard/admin/activity">Clear</Link>
        </form>
        {data.items.length ? (
          <div className="hm-ad-pane hm-ad-pane--act" tabIndex={0} role="region" aria-label="Activity, scrolls">
            <table className="hm-ad-tbl hm-ad-tbl--act">
              <caption className="visually-hidden">Audited platform and organization activity</caption>
              <thead><tr><th scope="col">When (UTC)</th><th scope="col">Organization</th><th scope="col">Action</th><th scope="col">Resource</th></tr></thead>
              <tbody>{data.items.map((row) => (
                <tr key={row.id}>
                  <td className="hm-ad-nowrap">{adminDate(row.occurredAt)}</td>
                  <td>{row.organizationId ? <Link className="hm-link" href={`/dashboard/admin/organizations/${row.organizationId}`}>{names.get(row.organizationId) ?? row.organizationId}</Link> : "Platform"}</td>
                  <td><code className="hm-ad-code">{row.action}</code></td>
                  <td>{row.eventId ? <Link className="hm-link" href={`/dashboard/admin/events/${row.eventId}`}>{row.resourceType.replaceAll("_", " ")}</Link> : row.resourceType.replaceAll("_", " ")}
                    {row.resourceId && <span className="hm-ad-meta hm-ad-id">{row.resourceId}</span>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <p className="hm-ad-empty">No activity matches these filters.</p>}
        <nav className="hm-ad-pager" aria-label="Activity pages">
          {cursor && <Link className="hm-link" href={adminUrl("/dashboard/admin/activity", filters)}>Newest activity</Link>}
          {data.nextCursor && <Link className="hm-link" href={adminUrl("/dashboard/admin/activity", { ...filters, cursor: data.nextCursor })}>Older activity</Link>}
        </nav>
      </section>
    </main>
  );
}
