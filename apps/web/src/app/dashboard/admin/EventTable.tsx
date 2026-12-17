import Link from "next/link";
import { adminDate, type AdminEvent } from "../../../lib/admin-overview.ts";
import { statusLabel, statusTone } from "../../../components/format.ts";
export function EventTable({ items }: { items: AdminEvent[] }) {
  return items.length ? <div className="table-wrap"><table>
    <caption className="sr-only">Events across organizations</caption>
    <thead><tr><th scope="col">Event</th><th scope="col">Organization</th><th scope="col">Starts</th>
      <th scope="col">Status</th><th scope="col">Gallery</th></tr></thead>
    <tbody>{items.map(event => <tr key={event.id}>
      <td><Link href={`/dashboard/admin/events/${event.id}`}>{event.name}</Link><br/><small>{event.slug}</small></td>
      <td><Link href={`/dashboard/admin/organizations/${event.organizationId}`}>{event.organizationName}</Link>
        {event.organizationStatus !== "active" && <small className="admin-block">{statusLabel(event.organizationStatus)}</small>}</td>
      <td>{adminDate(event.startsAt, event.timezoneName)}<small className="admin-block">{event.timezoneName}</small></td>
      <td><span className={`badge ${statusTone(event.status)}`}>{statusLabel(event.status)}</span></td>
      <td>{statusLabel(event.galleryMode)}</td>
    </tr>)}</tbody>
  </table></div> : <p className="admin-empty">No events match these filters.</p>;
}
