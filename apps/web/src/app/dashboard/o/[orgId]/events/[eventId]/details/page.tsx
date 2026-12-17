import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { formatDateTime } from "../../../../../../../components/format.ts";
import { brandingRows } from "../../../../../../../lib/event-details.ts";
import { toLocalInput } from "../../../../../../../lib/forms.ts";
import { ERRORS } from "../../../../../../../lib/notices.ts";
import { requireEvent } from "../../../../../../../server/staff.ts";
import { updateEvent } from "../actions.ts";
import { DetailsTabs } from "./DetailsTabs.tsx";
import { Cover, EventCardPreview, Tile, brandVars, type PreviewEvent } from "./EventPreview.tsx";
import { WhenFields } from "./WhenFields.tsx";
import "./details.css";

const GALLERY_LABEL: Record<string, string> = {
  free: "Free",
  prepaid: "Prepaid by the organizer",
  paid: "Paid",
};

/**
 * P6-008: event details, moved out of the overview's folded sections. Branding has its own tab.
 * P6-021 (round 17 board): Name, When and Where under heavy rules with the "Runners see"
 * read-back, and beside the form the event card plus where branding and gallery mode stand.
 */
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
  const search = await searchParams;
  // A taken web address name is the only conflict this form can meet: say so under the field.
  const slugTaken = search.error === "conflict";
  const preview: PreviewEvent = {
    name: event.name,
    startsAt: event.startsAt,
    timezoneName: event.timezoneName,
    locationLabel: event.locationLabel,
    organizerName: org.name,
    coverSrc: event.hasCover ? `${base}/branding/cover` : null,
    logoSrc: event.hasLogo ? `${base}/branding/logo` : null,
    color: event.brandPrimaryColor,
  };
  const when = formatDateTime(event.startsAt, event.timezoneName);
  return (
    <div className="hm hm-det">
      <DetailsTabs base={base} />
      <Flash params={slugTaken ? { ...search, error: undefined } : search} />
      <div className="hm-det-grid">
        <form className="hm-det-form" action={updateEvent}>
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          <div className="hm-det-peek" aria-hidden="true">
            <Cover src={preview.coverSrc} color={preview.color} />
            <div>
              <strong>{event.name}</strong>
              <span>{event.locationLabel ? `${when}. ${event.locationLabel}` : when}</span>
            </div>
          </div>

          <section className="hm-det-sec" aria-labelledby="det-name">
            <div className="hm-det-sec__head">
              <h2 id="det-name">Name</h2>
              <p>On the event page, the event card and runners’ emails</p>
            </div>
            <label className="hm-det-field">
              <span>Event name</span>
              <input name="name" required maxLength={200} defaultValue={event.name} />
            </label>
            <label className="hm-det-field">
              <span>Web address name</span>
              <input
                name="slug"
                required
                maxLength={63}
                pattern="[a-z0-9]+(-[a-z0-9]+)*"
                defaultValue={event.slug}
                aria-describedby={slugTaken ? "det-slug-hint det-slug-err" : "det-slug-hint"}
                aria-invalid={slugTaken ? "true" : undefined}
                spellCheck={false}
                autoComplete="off"
              />
              <span className="hm-det-hint" id="det-slug-hint">Lowercase letters, digits and single hyphens. No spaces.</span>
              {slugTaken ? <span className="hm-det-err" id="det-slug-err" role="alert">{ERRORS.conflict}</span> : null}
            </label>
          </section>

          <section className="hm-det-sec" aria-labelledby="det-when">
            <div className="hm-det-sec__head">
              <h2 id="det-when">When</h2>
              <p>Required before publishing</p>
            </div>
            <WhenFields startsAt={toLocalInput(event.startsAt, event.timezoneName)} timezoneName={event.timezoneName} />
          </section>

          <section className="hm-det-sec" aria-labelledby="det-where">
            <div className="hm-det-sec__head">
              <h2 id="det-where">Where</h2>
              <p>Optional</p>
            </div>
            <label className="hm-det-field">
              <span>Location</span>
              <input name="locationLabel" maxLength={200} defaultValue={event.locationLabel ?? ""} placeholder="Optional" aria-describedby="det-where-hint" />
              <span className="hm-det-hint" id="det-where-hint">Shown under the name on the event page and the event card.</span>
            </label>
          </section>

          <div className="hm-det-savebar">
            <button type="submit" className="hm-btn hm-btn--primary hm-det-btn">Save details</button>
            <p>Runners see changes as soon as you save.</p>
          </div>
        </form>

        <aside className="hm-det-aside" aria-label="What runners see">
          <section className="hm-det-panel" aria-labelledby="det-card-title">
            <div className="hm-det-panel__head"><h2 id="det-card-title">How runners see it</h2></div>
            <EventCardPreview event={preview} />
            <p className="hm-det-quiet">The event card in the event directory, from the saved details and your branding.</p>
          </section>

          <section className="hm-det-panel" aria-labelledby="det-branding-title">
            <div className="hm-det-panel__head">
              <h2 id="det-branding-title">Branding</h2>
              <Link className="hm-link" href={`${base}/details/branding`}>Open branding</Link>
            </div>
            <ul className="hm-det-rows">
              {brandingRows(event).map((row) => (
                <li key={row.key}>
                  {row.key === "cover" ? (
                    preview.coverSrc ? <Cover src={preview.coverSrc} color={preview.color} /> : <span className="hm-det-thumb-none" aria-hidden="true" />
                  ) : row.key === "logo" ? (
                    <Tile src={preview.logoSrc} name={event.name} size="xs" color={preview.color} />
                  ) : (
                    <span className="hm-det-sw" style={brandVars(preview.color)} aria-hidden="true" />
                  )}
                  <b>{row.label}</b>
                  <span className="hm-det-tag">{row.set ? "Set" : "Not set"}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="hm-det-panel" aria-labelledby="det-gallery-title">
            <div className="hm-det-panel__head">
              <h2 id="det-gallery-title">Gallery mode</h2>
              <Link className="hm-link" href={`${base}/gallery-mode`}>Open gallery mode</Link>
            </div>
            <p>
              <strong>{GALLERY_LABEL[event.galleryMode] ?? "Paid"}.</strong>{" "}
              <span className="hm-det-quiet">Free, prepaid or paid is set on the gallery mode page by owners, admins and billing members.</span>
            </p>
          </section>
        </aside>
      </div>
    </div>
  );
}
