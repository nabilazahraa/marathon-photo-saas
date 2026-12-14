import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { toLocalInput } from "../../../../../../../lib/forms.ts";
import { requireEvent } from "../../../../../../../server/staff.ts";
import { updateEvent } from "../actions.ts";
import { DetailsTabs } from "./DetailsTabs.tsx";

const GALLERY_LABEL: Record<string, string> = {
  free: "Free",
  prepaid: "Prepaid by the organizer",
  paid: "Paid",
};

/** P6-008: event details, moved out of the overview's folded sections. Branding has its own tab. */
export default async function EventDetailsPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { org, event } = await requireEvent(orgId, eventId, "manage");
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  return (
    <>
      <DetailsTabs base={base} />
      <Flash params={await searchParams} />
      <div className="two-col">
        <section className="card" aria-labelledby="details-title">
          <h2 id="details-title" className="card-title">Event details</h2>
          <form className="stack plain" action={updateEvent}>
            {ids}
            <label>Event name<input name="name" required maxLength={200} defaultValue={event.name} /></label>
            <label>
              Web address name
              <input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" defaultValue={event.slug} />
              <span className="hint">Lowercase letters, digits and single hyphens. No spaces.</span>
            </label>
            <label>
              Timezone
              <input name="timezoneName" required maxLength={64} defaultValue={event.timezoneName} />
              <span className="hint">An IANA timezone name, for example Asia/Karachi or Europe/London.</span>
            </label>
            <label>
              Start date and time
              <input name="startsAt" type="datetime-local" defaultValue={toLocalInput(event.startsAt, event.timezoneName)} />
              <span className="hint">In the event’s timezone. Required before publishing.</span>
            </label>
            <label>Location<input name="locationLabel" maxLength={200} defaultValue={event.locationLabel ?? ""} placeholder="Optional" /></label>
            <div><button type="submit">Save details</button></div>
          </form>
        </section>

        <div>
          <section className="card" aria-labelledby="branding-title">
            <h2 id="branding-title" className="card-title">Logo, cover and colour</h2>
            <p className="muted" style={{ margin: "0 0 12px" }}>
              What runners see on the event page, the event directory and their gallery.
            </p>
            <Link className="button button-outline" href={`${base}/details/branding`}>Open branding</Link>
          </section>
          <section className="card" aria-labelledby="gallery-title">
            <h2 id="gallery-title" className="card-title">Gallery mode</h2>
            <p className="muted" style={{ margin: "0 0 12px" }}>
              Currently <strong>{GALLERY_LABEL[event.galleryMode] ?? "Paid"}</strong>. Free, prepaid or paid is set on the
              gallery mode page by owners, admins and billing members.
            </p>
            <Link className="button button-outline" href={`${base}/gallery-mode`}>Open gallery mode</Link>
          </section>
        </div>
      </div>
    </>
  );
}
