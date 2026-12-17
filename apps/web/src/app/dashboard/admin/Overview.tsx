import Link from "next/link";
import { formatMinor } from "../../../components/format.ts";
import { formatSignedMinor } from "../../../lib/payouts.ts";
import type { AdminOverview } from "../../../lib/admin-overview.ts";

export function Overview({ data, event = false }: { data: AdminOverview; event?: boolean }) {
  const stats = [
    ...(!event ? [["Organizations", data.organizations], ["Events", data.events]] : []),
    ["Live events", data.liveEvents], ["Drafts", data.draftEvents], ["Archived", data.archivedEvents],
    ["Active staff", data.staff], ["Active registrations", data.registrations], ["Photo records", data.photos],
    ["Published photos", data.publishedPhotos], ["Processing jobs", data.processingJobs],
    ["Failed processing / validation", data.failedJobs], ["Orders", data.orders],
  ];
  return <section aria-label="Overview">
    <dl className="admin-stats">{stats.map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value?.toLocaleString("en-GB")}</dd></div>,
    )}</dl>
    <h2>Sales and balances</h2>
    <p className="muted">Recorded platform collections, by currency. {data.testOrders > 0
      ? `Includes ${data.testOrders} test-mode orders; these are simulated payments.`
      : "Includes all recorded orders; live payments require the configured payment provider."}
      {event ? " Organizer payouts are recorded per organization and are not allocated to individual events." : ""}
    </p>
    {data.money.length ? <div className="table-wrap"><table>
      <caption className="sr-only">Recorded sales and balances by currency</caption>
      <thead><tr><th scope="col">Currency</th><th scope="col">Sales</th><th scope="col">Refunded</th>
        <th scope="col">Refunds in progress</th>{!event && <th scope="col">Paid out</th>}
        <th scope="col">{event ? "Sales less refunds" : "Owed to organizers"}</th></tr></thead>
      <tbody>{data.money.map(row => <tr key={row.currency}>
        <td>{row.currency}</td><td>{formatMinor(row.salesMinor, row.currency)}</td>
        <td>{formatMinor(row.refundedMinor, row.currency)}</td>
        <td>{formatMinor(row.pendingRefundMinor, row.currency)}</td>
        {!event && <td>{formatMinor(row.paidOutMinor, row.currency)}</td>}
        <td>{formatSignedMinor(row.balanceMinor, row.currency)}</td>
      </tr>)}</tbody>
    </table></div> : <p className="admin-empty">No recorded platform collections or payouts yet.</p>}
  </section>;
}

export function AdminNav() {
  return <nav className="admin-nav" aria-label="Platform administration">
    <Link href="/dashboard/admin">Overview &amp; organizations</Link>
    <Link href="/dashboard/admin/events">All events</Link>
    <Link href="/dashboard/admin/activity">Activity</Link>
    <Link href="/dashboard/admin/jobs">Failed jobs</Link>
    <Link href="/dashboard/admin/payouts">Organizer payouts</Link>
  </nav>;
}
