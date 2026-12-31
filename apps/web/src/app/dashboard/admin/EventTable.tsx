import Link from "next/link";
import { statusLabel } from "../../../components/format.ts";
import { adminDate, type AdminEvent } from "../../../lib/admin-overview.ts";
import { StatusTag } from "./AdminParts.tsx";

export function EventTable({ items, caption = "Events across organizations" }: { items: AdminEvent[]; caption?: string }) {
  return items.length ? (
    <div className="hm-ad-wrap">
      <table className="hm-ad-tbl hm-ad-tbl--ev">
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr><th scope="col">Event</th><th scope="col">Organization</th><th scope="col">Starts</th>
            <th scope="col">Status</th><th scope="col">Gallery</th></tr>
        </thead>
        <tbody>
          {items.map((event) => (
            <tr key={event.id}>
              <td><Link className="hm-link" href={`/dashboard/admin/events/${event.id}`}>{event.name}</Link><span className="hm-ad-meta">{event.slug}</span></td>
              <td><Link className="hm-link" href={`/dashboard/admin/organizations/${event.organizationId}`}>{event.organizationName}</Link>
                {event.organizationStatus !== "active" && <span className="hm-ad-meta">{statusLabel(event.organizationStatus)}</span>}</td>
              <td>{adminDate(event.startsAt, event.timezoneName)}<span className="hm-ad-meta">{event.timezoneName}</span></td>
              <td><StatusTag status={event.status} />
                {event.hidden ? <span className="hm-ad-meta">Hidden from runners</span>
                  : event.status === "published" && event.listingStatus === "pending" ? <span className="hm-ad-meta">Waiting for approval</span>
                    : event.status === "published" && event.listingStatus === "rejected" ? <span className="hm-ad-meta">Not approved</span> : null}</td>
              <td>{statusLabel(event.galleryMode)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : <p className="hm-ad-empty">No events match these filters.</p>;
}
