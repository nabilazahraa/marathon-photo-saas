import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../components/Flash.tsx";
import { formatMinor, statusLabel } from "../../../../../components/format.ts";
import { adminDate, utcInput, type AdminEventDetails } from "../../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { load, requireViewer } from "../../../../../server/staff.ts";
import { Overview } from "../../Overview.tsx";
import { saveAdminEvent } from "./actions.ts";

export default async function AdminEventPage({ params, searchParams }: {
  params: Promise<{ eventId: string }>; searchParams: Promise<SearchParams>;
}) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const id = parseUuid((await params).eventId);
  if (!id) notFound();
  const { event, overview } = await load(client.get<AdminEventDetails>(`/v1/admin/events/${id}`));
  return <main id="main-content">
    <p><Link href="/dashboard/admin/events">All events</Link> / <Link href={`/dashboard/admin/organizations/${event.organizationId}`}>{event.organizationName}</Link></p>
    <h1>{event.name}</h1><Flash params={await searchParams}/>
    <dl className="admin-meta">
      <div><dt>Status</dt><dd>{statusLabel(event.status)}</dd></div>
      <div><dt>Organization</dt><dd>{event.organizationName} ({event.organizationStatus})</dd></div>
      <div><dt>Starts</dt><dd>{adminDate(event.startsAt, event.timezoneName)}<small className="admin-block">{event.timezoneName}</small></dd></div>
      <div><dt>Location</dt><dd>{event.locationLabel || "Not set"}</dd></div>
      <div><dt>Gallery</dt><dd>{statusLabel(event.galleryMode)}</dd></div>
      <div><dt>Selling</dt><dd>{event.paymentsEnabled ? "Enabled" : "Off"}</dd></div>
      <div><dt>Face indexing / search</dt><dd>{event.faceIndexingEnabled ? "On" : "Off"} / {event.faceSearchEnabled ? "On" : "Off"}</dd></div>
      <div><dt>Face retention deadline</dt><dd>{event.faceRetentionUntil ? adminDate(event.faceRetentionUntil) + " UTC" : "Not set"}</dd></div>
      <div><dt>Event address name</dt><dd>{event.slug}</dd></div>
      <div><dt>Created</dt><dd>{adminDate(event.createdAt)} UTC</dd></div>
    </dl>
    <Overview data={overview} event/>
    <h2>Races and checkpoints</h2>
    {event.races.length ? event.races.map(race => <section key={race.id}>
      <h3>{race.name} {race.distanceM !== null && `· ${race.distanceM / 1000} km`} <small>({race.status})</small></h3>
      <ul>{event.checkpoints.filter(c => c.raceId === race.id).map(c =>
        <li key={c.id}>{c.name}{c.distanceM !== null && ` — ${c.distanceM / 1000} km`} ({c.status})</li>)}</ul>
      {!event.checkpoints.some(c => c.raceId === race.id) && <p className="muted">No checkpoints.</p>}
    </section>) : <p className="admin-empty">No races configured.</p>}
    <h2>Photo prices</h2>
    {event.products.length ? <div className="table-wrap"><table><thead><tr><th scope="col">Product</th><th scope="col">Price</th><th scope="col">Status</th></tr></thead>
      <tbody>{event.products.map(p => <tr key={p.id}><td>{p.kind === "single_photo" ? "Single photo" : "All event photos"}</td>
        <td>{formatMinor(p.priceMinor, p.currency)}</td><td>{p.active ? "Active" : "Inactive"}</td></tr>)}</tbody>
    </table></div> : <p>No photo prices configured.</p>}
    <p><Link href={`/dashboard/admin/activity?organizationId=${event.organizationId}&eventId=${id}`}>View event activity</Link></p>
    <details className="admin-editor"><summary>Edit event details</summary>
      <p>Changes are saved as platform-administrator actions and recorded in activity. Concurrent edits are refused; reload before trying again.</p>
      <form action={saveAdminEvent} className="stack">
        <input type="hidden" name="eventId" value={id}/>
        <input type="hidden" name="expectedVersion" value={event.version}/>
        <label>Name<input name="name" defaultValue={event.name} required maxLength={200}/></label>
        <label>Location<input name="locationLabel" defaultValue={event.locationLabel ?? ""} maxLength={200}/></label>
        <label>Start date and time (UTC)<input type="datetime-local" step="any" name="startsAt" defaultValue={utcInput(event.startsAt)}/></label>
        <p className="muted">Enter UTC. Current runner-facing time: {adminDate(event.startsAt, event.timezoneName)} ({event.timezoneName}). Leave empty to remove the schedule.</p>
        <label>Display timezone<input name="timezoneName" defaultValue={event.timezoneName} required maxLength={100}/></label>
        <button type="submit">Save event details</button>
      </form>
    </details>
  </main>;
}
