import Link from "next/link";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { formatDateTime, statusLabel, statusTone } from "../../../../components/format.ts";
import { Icon } from "../../../../components/Icon.tsx";
import { OrgHeader } from "../../../../components/OrgHeader.tsx";
import { roleAllows } from "../../../../lib/roles.ts";
import type { OrganizerEvent, Page } from "../../../../lib/types.ts";
import { load, requireOrg } from "../../../../server/staff.ts";
import { createEvent } from "./actions.ts";

const CURSOR = /^[0-9a-f-]{36}$/i;

function timeZones(): string[] {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return [];
  }
}

export default async function EventsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { client, org } = await requireOrg((await params).orgId);
  const query = await searchParams;
  const cursor = typeof query.cursor === "string" && CURSOR.test(query.cursor) ? query.cursor : undefined;
  const events = await load(
    client.get<Page<OrganizerEvent>>("/v1/organizer/events", { organizationId: org.id, cursor }),
  );
  const canManage = roleAllows(org.role, "manage");
  const base = `/dashboard/o/${org.id}`;
  const none = events.items.length === 0;
  return (
    <>
      <OrgHeader org={org} />
      <Flash params={query} />
      <div className="page-head">
        <h2>{org.role === "photographer" ? "Assigned events" : "Events"}</h2>
      </div>
      {canManage ? (
        <details className="disclosure" id="new-event" open={none && !cursor}>
          <summary>Create a new event</summary>
          <div className="disclosure-body">
            <form className="stack" action={createEvent}>
              <input type="hidden" name="organizationId" value={org.id} />
              <label>Event name<input name="name" required maxLength={200} placeholder="City Marathon 2027" /></label>
              <label>
                Web address name
                <input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="city-marathon-2027" />
                <span className="hint">Lowercase letters, digits and single hyphens. No spaces.</span>
              </label>
              <label>
                Timezone
                <input name="timezoneName" required defaultValue="Asia/Karachi" maxLength={64} list="timezones" />
                <span className="hint">Start typing a city, for example “Karachi” or “London”.</span>
              </label>
              <datalist id="timezones">{timeZones().map((zone) => <option key={zone} value={zone} />)}</datalist>
              <label>
                Start date and time
                <input name="startsAt" type="datetime-local" />
                <span className="hint">In the event’s timezone. Optional for now, but required before publishing.</span>
              </label>
              <label>Location <input name="locationLabel" maxLength={200} placeholder="Optional" /></label>
              <label>
                Gallery
                <select name="galleryMode" defaultValue="paid">
                  <option value="paid">Paid — runners buy their photos</option>
                  <option value="free">Free — runners get their photos at no cost</option>
                </select>
              </label>
              <button type="submit">Create draft event</button>
              <span className="hint">Drafts are private. Nothing is public until you publish.</span>
            </form>
          </div>
        </details>
      ) : null}
      {none ? (
        <div className="empty-state compact">
          <span className="empty-icon"><Icon name="calendar" size={28} /></span>
          <h3>{cursor ? "No more events" : canManage ? "No events yet" : "No events are assigned to you yet"}</h3>
          <p>
            {cursor
              ? "You have reached the end of the list."
              : canManage
                ? "Create your first event with the form above. It stays a private draft until you publish it."
                : "An owner or admin of this organization needs to assign you to an event."}
          </p>
        </div>
      ) : (
        <div className="grid">
          {events.items.map((event, index) => (
            <article className="card event-list-card" key={event.id}>
              <div className={`event-list-art art-variant-${index % 3}`} aria-hidden="true">
                <div className="mini-track"><span /><span /><span /><span /></div>
              </div>
              <span className={`badge ${statusTone(event.status)}`}>{statusLabel(event.status)}</span>
              <h3><Link href={`${base}/events/${event.id}`}>{event.name}</Link></h3>
              <p>{formatDateTime(event.startsAt, event.timezoneName)}</p>
              {event.locationLabel ? <p>{event.locationLabel}</p> : null}
            </article>
          ))}
        </div>
      )}
      {cursor || events.nextCursor ? (
        <p className="pager">
          {cursor ? <Link className="button button-outline" href={base}>First page</Link> : null}
          {events.nextCursor ? (
            <Link className="button button-outline" href={`${base}?cursor=${encodeURIComponent(events.nextCursor)}`}>More events</Link>
          ) : null}
        </p>
      ) : null}

    </>
  );
}
