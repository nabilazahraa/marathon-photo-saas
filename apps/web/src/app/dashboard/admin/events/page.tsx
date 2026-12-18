import Link from "next/link";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../components/Flash.tsx";
import { first, adminUrl, eventStatus, type AdminPage, type AdminEvent } from "../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import type { AdminOrganization, Page } from "../../../../lib/types.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { AdminHead } from "../AdminParts.tsx";
import { EventTable } from "../EventTable.tsx";

/** P6-040 (round 35c): every organization's events, filtered and paged by the API. */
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
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="All events"
        lede="Inspect every organization’s events, including drafts and archived events." />
      <section className="hm-ad-sec" aria-label="Events">
        <form method="get" className="hm-ad-find">
          <label className="hm-ad-field hm-ad-field--find"><span>Search events or organizations</span>
            <input name="q" defaultValue={q} maxLength={100} type="search" /></label>
          <label className="hm-ad-field"><span>Organization</span>
            <select name="organizationId" defaultValue={org ?? ""}><option value="">All organizations</option>
              {orgs.items.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
          <label className="hm-ad-field"><span>Status</span>
            <select name="status" defaultValue={status ?? ""}><option value="">Every status</option>
              <option value="draft">Draft</option><option value="published">Live</option><option value="archived">Archived</option>
            </select></label>
          <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Apply filters</button>
          <Link className="hm-link" href="/dashboard/admin/events">Clear</Link>
        </form>
        <EventTable items={data.items} />
        <nav className="hm-ad-pager" aria-label="Event pages">
          {cursor && <Link className="hm-link" href={adminUrl("/dashboard/admin/events", values)}>First page</Link>}
          {data.nextCursor && <Link className="hm-link" href={adminUrl("/dashboard/admin/events", { ...values, cursor: data.nextCursor })}>Next page</Link>}
        </nav>
      </section>
    </main>
  );
}
