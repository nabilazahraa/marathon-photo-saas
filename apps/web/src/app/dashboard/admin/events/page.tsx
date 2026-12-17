import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { first, adminUrl, eventStatus, type AdminPage, type AdminEvent } from "../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import type { AdminOrganization, Page } from "../../../../lib/types.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { EventTable } from "../EventTable.tsx";

export default async function AllEventsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const org = parseUuid(first(params.organizationId)) ?? undefined;
  const cursor = parseUuid(first(params.cursor)) ?? undefined;
  const status = eventStatus(first(params.status));
  const q = first(params.q).trim().slice(0, 100);
  const [data, orgs] = await Promise.all([
    load(client.get<AdminPage<AdminEvent>>("/v1/admin/events", { organizationId: org, status, q, cursor })),
    load(client.get<Page<AdminOrganization>>("/v1/admin/organizations")),
  ]);
  const values = { organizationId: org, status, q };
  return <main id="main-content">
    <p className="muted">Platform administration</p><h1>All events</h1>
    <p>Inspect every organization&apos;s events, including drafts and archived events.</p>
    <form method="get" className="admin-filters">
      <label>Search events or organizations<input name="q" defaultValue={q} maxLength={100} type="search"/></label>
      <label>Organization<select name="organizationId" defaultValue={org ?? ""}><option value="">All organizations</option>
        {orgs.items.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
      <label>Status<select name="status" defaultValue={status ?? ""}><option value="">Every status</option>
        <option value="draft">Draft</option><option value="published">Live</option><option value="archived">Archived</option>
      </select></label><button type="submit">Apply filters</button><Link href="/dashboard/admin/events">Clear</Link>
    </form>
    <EventTable items={data.items}/>
    <nav className="admin-pager" aria-label="Event pages">
      {cursor && <Link href={adminUrl("/dashboard/admin/events", values)}>First page</Link>}
      {data.nextCursor && <Link href={adminUrl("/dashboard/admin/events", { ...values, cursor: data.nextCursor })}>Next page</Link>}
    </nav>
  </main>;
}
