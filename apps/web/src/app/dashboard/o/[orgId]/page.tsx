import Link from "next/link";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { formatDateTime, statusLabel } from "../../../../components/format.ts";
import { roleAllows } from "../../../../lib/roles.ts";
import type { OrganizerEvent, Page } from "../../../../lib/types.ts";
import { load, requireOrg } from "../../../../server/staff.ts";
import { createEvent } from "./actions.ts";

const CURSOR = /^[0-9a-f-]{36}$/i;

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
  return (
    <>
      <Flash params={query} />
      <h2>{org.role === "photographer" ? "Assigned events" : "Events"}</h2>
      {events.items.length === 0 ? (
        <p className="muted">
          {canManage ? "No events yet." : "No events are assigned to you yet."}
        </p>
      ) : (
        <div className="grid">
          {events.items.map((event) => (
            <article className="card" key={event.id}>
              <h3 style={{ margin: 0 }}>
                <Link href={`${base}/events/${event.id}`}>{event.name}</Link>
              </h3>
              <p className="muted" style={{ margin: "4px 0" }}>
                {formatDateTime(event.startsAt, event.timezoneName)}
              </p>
              <span className="badge">{statusLabel(event.status)}</span>
            </article>
          ))}
        </div>
      )}
      {events.nextCursor ? (
        <p><Link href={`${base}?cursor=${encodeURIComponent(events.nextCursor)}`}>More events</Link></p>
      ) : null}

      {canManage ? (
        <>
          <h2>New event</h2>
          <form className="stack" action={createEvent}>
            <input type="hidden" name="organizationId" value={org.id} />
            <label>Name<input name="name" required maxLength={200} /></label>
            <label>Slug<input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label>
            <label>Timezone (IANA)<input name="timezoneName" required defaultValue="Asia/Karachi" maxLength={64} /></label>
            <label>Start (local time, optional)<input name="startsAt" type="datetime-local" /></label>
            <label>Location (optional)<input name="locationLabel" maxLength={200} /></label>
            <label>
              Gallery
              <select name="galleryMode" defaultValue="paid">
                <option value="paid">Paid</option>
                <option value="free">Free</option>
              </select>
            </label>
            <button type="submit">Create draft event</button>
          </form>
        </>
      ) : null}
    </>
  );
}
