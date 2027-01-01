import Link from "next/link";
import { notFound } from "next/navigation";
import { ConfirmDialog } from "../../../../../components/ConfirmDialog.tsx";
import { Flash, type SearchParams } from "../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../components/format.ts";
import { adminDate, utcInput, type AdminEventDetails } from "../../../../../lib/admin-overview.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { money } from "../../../../../lib/org-payouts.ts";
import { load, requireViewer } from "../../../../../server/staff.ts";
import { AdminHead, AdminSection, Counts, MoneySection, StatusTag } from "../../AdminParts.tsx";
import { saveAdminEvent, setEventHidden } from "./actions.ts";

const km = (m: number) => `${m / 1000} km`;

/** P6-040 (round 35d): one event. Save event details is the page's one lime button. */
export default async function AdminEventPage({ params, searchParams }: {
  params: Promise<{ eventId: string }>; searchParams: Promise<SearchParams>;
}) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const id = parseUuid((await params).eventId);
  if (!id) notFound();
  const { event, overview } = await load(client.get<AdminEventDetails>(`/v1/admin/events/${id}`));
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead
        crumb={<><Link className="hm-link" href="/dashboard/admin/events">All events</Link> / <Link className="hm-link" href={`/dashboard/admin/organizations/${event.organizationId}`}>{event.organizationName}</Link></>}
        title={event.name}
        actions={<Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/admin/activity?organizationId=${event.organizationId}&eventId=${id}`}>View event activity</Link>}
      />
      <Flash params={await searchParams} />
      <dl className="hm-ad-met hm-ad-met--wide">
        <div><dt>Status</dt><dd><StatusTag status={event.status} /></dd></div>
        <div><dt>Organization</dt><dd>{event.organizationName} ({event.organizationStatus})</dd></div>
        <div><dt>Starts</dt><dd>{adminDate(event.startsAt, event.timezoneName)}<span className="hm-ad-meta">{event.timezoneName}</span></dd></div>
        <div><dt>Location</dt><dd>{event.locationLabel || "Not set"}</dd></div>
        <div><dt>Gallery</dt><dd>{statusLabel(event.galleryMode)}</dd></div>
        <div><dt>Selling</dt><dd>{event.paymentsEnabled ? "Enabled" : "Off"}</dd></div>
        <div><dt>Face indexing / search</dt><dd>{event.faceIndexingEnabled ? "On" : "Off"} / {event.faceSearchEnabled ? "On" : "Off"}</dd></div>
        <div><dt>Face retention deadline</dt><dd>{event.faceRetentionUntil ? adminDate(event.faceRetentionUntil) + " UTC" : "Not set"}</dd></div>
        <div><dt>Event address name</dt><dd>{event.slug}</dd></div>
        <div><dt>Created</dt><dd>{adminDate(event.createdAt)} UTC</dd></div>
      </dl>
      <div className="hm-ad-rv">
        <div className="hm-ad-rv__main">
          <MoneySection data={overview} event id="hm-ad-money" />
          <AdminSection id="hm-ad-races" title="Races and checkpoints">
            {event.races.length ? (
              <ul className="hm-ad-races">
                {event.races.map((race) => {
                  const points = event.checkpoints.filter((c) => c.raceId === race.id);
                  return (
                    <li key={race.id} className="hm-ad-race">
                      <p><strong>{race.name}</strong> <span className="hm-ad-meta hm-ad-meta--in">{race.distanceM !== null ? `${km(race.distanceM)} ` : ""}({race.status})</span></p>
                      {points.length ? (
                        <ol>{points.map((c) => (
                          <li key={c.id}>{c.name} <span className="hm-ad-meta hm-ad-meta--in">{c.distanceM !== null ? `${km(c.distanceM)} ` : ""}({c.status})</span></li>
                        ))}</ol>
                      ) : <p className="hm-ad-quiet">No checkpoints.</p>}
                    </li>
                  );
                })}
              </ul>
            ) : <p className="hm-ad-empty">No races configured.</p>}
          </AdminSection>
          <AdminSection id="hm-ad-prices" title="Photo prices">
            {event.products.length ? (
              <div className="hm-ad-wrap">
                <table className="hm-ad-tbl">
                  <caption className="visually-hidden">Photo prices</caption>
                  <thead><tr><th scope="col">Product</th><th scope="col" className="hm-ad-num">Price</th><th scope="col">Status</th></tr></thead>
                  <tbody>{event.products.map((p) => (
                    <tr key={p.id}><td>{p.kind === "single_photo" ? "Single photo" : "All event photos"}</td>
                      <td className="hm-ad-num">{money(p.priceMinor, p.currency)}</td><td>{p.active ? "Active" : "Inactive"}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <p className="hm-ad-empty">No photo prices configured.</p>}
          </AdminSection>
          <details className="hm-ad-fold">
            <summary>Edit event details</summary>
            <div className="hm-ad-fold__body">
              <p>Changes are saved as platform-administrator actions and recorded in activity. Concurrent edits are refused; reload before trying again.</p>
              <form action={saveAdminEvent} className="hm-ad-form">
                <input type="hidden" name="eventId" value={id} />
                <input type="hidden" name="expectedVersion" value={event.version} />
                <label className="hm-ad-field"><span>Name</span><input name="name" defaultValue={event.name} required maxLength={200} /></label>
                <label className="hm-ad-field"><span>Location</span><input name="locationLabel" defaultValue={event.locationLabel ?? ""} maxLength={200} /></label>
                <label className="hm-ad-field"><span>Start date and time (UTC)</span><input type="datetime-local" step="any" name="startsAt" defaultValue={utcInput(event.startsAt)} /></label>
                <p className="hm-ad-quiet">Enter UTC. Current runner-facing time: {adminDate(event.startsAt, event.timezoneName)} ({event.timezoneName}). Leave empty to remove the schedule.</p>
                <label className="hm-ad-field"><span>Display timezone</span><input name="timezoneName" defaultValue={event.timezoneName} required maxLength={100} /></label>
                <div><button type="submit" className="hm-btn hm-btn--primary">Save event details</button></div>
              </form>
            </div>
          </details>
        </div>
        <div className="hm-ad-rv__side">
          <section className="hm-ad-side" aria-labelledby="hm-ad-vis">
            <h2 id="hm-ad-vis">{event.hidden ? "Hidden from runners" : "Hide this event"}</h2>
            <p>{event.hidden
              ? "Runners can’t find it, open its page, sign in or download photos. Nothing was deleted."
              : "Takes it off the home page and search, and closes its page, runner sign-in and downloads until you show it again. Nothing is deleted."}</p>
            <form action={setEventHidden}>
              <input type="hidden" name="eventId" value={id} />
              <input type="hidden" name="hidden" value={event.hidden ? "no" : "yes"} />
              {event.hidden ? (
                <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Show again</button>
              ) : (
                <ConfirmDialog label="Hide event" title="Hide this event?" className="hm-btn hm-btn--secondary hm-btn--small"
                  body="Runners lose access at once, including those who have already paid. The organizer sees that fotosho has hidden it. You can show it again at any time." />
              )}
            </form>
          </section>
          <section className="hm-ad-side" aria-labelledby="hm-ad-in-ev">
            <h2 id="hm-ad-in-ev">In this event</h2>
            <Counts data={overview} scope="event" />
          </section>
        </div>
      </div>
    </main>
  );
}
