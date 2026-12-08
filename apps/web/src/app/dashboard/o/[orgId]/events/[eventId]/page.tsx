import Link from "next/link";
import ConfirmButton from "../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { formatDateTime, statusLabel, statusTone } from "../../../../../../components/format.ts";
import { toLocalInput } from "../../../../../../lib/forms.ts";
import { roleAllows } from "../../../../../../lib/roles.ts";
import type { Page, Race } from "../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../server/staff.ts";
import {
  changeEventStatus,
  createCheckpoint,
  createRace,
  updateCheckpoint,
  updateEvent,
  updateRace,
  uploadBranding,
} from "./actions.ts";

interface Transition {
  status: string;
  label: string;
  confirm?: string;
}

const NEXT_STATUS: Record<string, Transition[]> = {
  draft: [{ status: "published", label: "Publish event" }],
  published: [
    { status: "draft", label: "Unpublish", confirm: "Unpublish this event? It will disappear from the public event directory until you publish it again." },
    { status: "archived", label: "Archive", confirm: "Archive this event? It will be removed from the public event directory." },
  ],
};

const STATUS_NOTE: Record<string, string> = {
  draft: "This event is a private draft. Publishing lists it in the public event directory; a start time is required first.",
  published: "This event is live in the public event directory.",
  archived: "This event is archived and no longer listed publicly.",
};

const GALLERY_LABEL: Record<string, string> = {
  free: "Free",
  prepaid: "Prepaid by the organizer",
  paid: "Paid",
};

const distance = (metres: number | null) => (metres === null ? "Distance not set" : `${metres.toLocaleString("en-GB")} m`);

export default async function EventOverview({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId);
  const races = await load(client.get<Page<Race>>(`/v1/organizer/events/${event.id}/races`));
  const canManage = roleAllows(org.role, "manage");
  const canBill = roleAllows(org.role, "billing");
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const transitions = canManage ? (NEXT_STATUS[event.status] ?? []) : [];
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  return (
    <>
      <Flash params={await searchParams} />
      <section className="card" aria-label="Event summary">
        <dl className="facts">
          <div><dt>Starts</dt><dd>{formatDateTime(event.startsAt, event.timezoneName)}</dd></div>
          <div><dt>Timezone</dt><dd>{event.timezoneName}</dd></div>
          <div><dt>Location</dt><dd>{event.locationLabel ?? "Not set"}</dd></div>
          <div>
            <dt>Gallery</dt>
            <dd>
              {GALLERY_LABEL[event.galleryMode] ?? "Paid"}
              {canBill ? <>{" · "}<Link href={`${base}/gallery-mode`}>Change gallery mode</Link></> : null}
            </dd>
          </div>
          <div><dt>Web address name</dt><dd>{event.slug}</dd></div>
          {event.brandPrimaryColor ? (
            <div><dt>Brand colour</dt><dd><span className="swatch" style={{ background: event.brandPrimaryColor }} aria-hidden />{event.brandPrimaryColor}</dd></div>
          ) : null}
        </dl>
        {event.hasCover ? (
          <div className="actions" style={{ marginBottom: 18 }}>
            {/* The logo is shown in the event header band above. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`${base}/branding/cover`} alt="Event cover" style={{ maxHeight: 120 }} />
          </div>
        ) : null}
        <div className="next-step">
          <p>{STATUS_NOTE[event.status] ?? `Status: ${statusLabel(event.status)}.`}</p>
          <div className="actions">
            {event.status === "published" ? (
              <Link className="button button-outline" href={`/events/${event.id}`}>View public page</Link>
            ) : null}
            {transitions.map((t) => (
              <form key={t.status} action={changeEventStatus}>
                {ids}
                <input type="hidden" name="status" value={t.status} />
                {t.confirm ? (
                  <ConfirmButton confirm={t.confirm} className="secondary">{t.label}</ConfirmButton>
                ) : (
                  <button type="submit">{t.label}</button>
                )}
              </form>
            ))}
          </div>
        </div>
      </section>

      {canManage ? (
        <>
          <details className="disclosure">
            <summary>Edit event details</summary>
            <div className="disclosure-body">
              <form className="stack" action={updateEvent}>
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
                <p className="hint">
                  The gallery mode (free, prepaid or paid) is set on the{" "}
                  {canBill ? <Link href={`${base}/gallery-mode`}>gallery mode page</Link> : "gallery mode page, by owners, admins and billing staff"}.
                </p>
                <label>
                  Brand colour
                  <input name="brandPrimaryColor" maxLength={7} pattern="#[0-9A-Fa-f]{6}" defaultValue={event.brandPrimaryColor ?? ""} placeholder="#214E3D" />
                  <span className="hint">Optional. A hex colour such as #214E3D.</span>
                </label>
                <button type="submit">Save details</button>
              </form>
            </div>
          </details>

          <details className="disclosure">
            <summary>Logo and cover image</summary>
            <div className="disclosure-body">
              <form className="field-row" action={uploadBranding}>
                {ids}
                <label className="narrow-field">
                  Image
                  <select name="kind">
                    <option value="logo">Logo</option>
                    <option value="cover">Cover</option>
                  </select>
                </label>
                <label>
                  File
                  <input type="file" name="file" accept="image/png,image/jpeg,image/webp" required />
                </label>
                <button type="submit">Upload</button>
              </form>
              <span className="hint">PNG, JPEG or WebP, up to 2 MB. Uploading replaces the current image.</span>
            </div>
          </details>
        </>
      ) : null}

      <h2>Races and checkpoints</h2>
      <p className="section-note">
        A race is a distance runners enter, such as a 10K. Checkpoints are the places along it where photos are taken.
      </p>
      {races.items.length === 0 ? (
        <p className="muted">{canManage ? "No races yet. Add the first one below." : "No races yet."}</p>
      ) : null}
      {races.items.map((race) => (
        <section className="card" key={race.id} aria-label={`Race ${race.name}`}>
          <div className="page-head" style={{ marginBottom: canManage ? 16 : 0 }}>
            <h3 style={{ margin: 0 }}>
              {race.name} <small className="muted">{race.code}</small>{" "}
              <span className={`badge ${statusTone(race.status)}`}>{statusLabel(race.status)}</span>
            </h3>
            {canManage ? null : <span className="muted">{distance(race.distanceM)}</span>}
          </div>
          {canManage ? (
            <form className="field-row" action={updateRace}>
              {ids}
              <input type="hidden" name="raceId" value={race.id} />
              <label>Race name<input name="name" required maxLength={120} defaultValue={race.name} /></label>
              <label className="narrow-field">Distance (m)<input name="distanceM" type="number" min={1} defaultValue={race.distanceM ?? ""} /></label>
              <label className="narrow-field">Order<input name="sortOrder" type="number" defaultValue={race.sortOrder} /></label>
              <label className="narrow-field">
                Status
                <select name="status" defaultValue={race.status}>
                  <option value="active">Active</option>
                  <option value="archived">Archived</option>
                </select>
              </label>
              <button type="submit" className="secondary">Save race</button>
            </form>
          ) : null}
          <p className="subhead">Checkpoints</p>
          {race.checkpoints.length === 0 ? <p className="muted" style={{ marginBottom: 0 }}>No checkpoints yet.</p> : null}
          {race.checkpoints.length > 0 ? (
            <ul className="checkpoints">
              {race.checkpoints.map((cp) => (
                <li key={cp.id}>
                  {canManage ? (
                    <form className="field-row" action={updateCheckpoint}>
                      {ids}
                      <input type="hidden" name="checkpointId" value={cp.id} />
                      <label>Checkpoint name<input name="name" required maxLength={120} defaultValue={cp.name} /></label>
                      <label className="narrow-field">Distance (m)<input name="distanceM" type="number" min={0} defaultValue={cp.distanceM ?? ""} /></label>
                      <label className="narrow-field">Order<input name="sortOrder" type="number" defaultValue={cp.sortOrder} /></label>
                      <label className="narrow-field">
                        Status
                        <select name="status" defaultValue={cp.status}>
                          <option value="active">Active</option>
                          <option value="archived">Archived</option>
                        </select>
                      </label>
                      <button type="submit" className="secondary">Save</button>
                    </form>
                  ) : (
                    <>
                      {cp.name}{cp.distanceM !== null ? ` · ${distance(cp.distanceM)}` : ""}{" "}
                      <span className={`badge ${statusTone(cp.status)}`}>{statusLabel(cp.status)}</span>
                    </>
                  )}
                </li>
              ))}
            </ul>
          ) : null}
          {canManage && race.status === "active" ? (
            <details className="inline-more" style={{ marginTop: 14 }}>
              <summary>Add a checkpoint</summary>
              <form className="field-row" action={createCheckpoint}>
                {ids}
                <input type="hidden" name="raceId" value={race.id} />
                <label>Checkpoint name<input name="name" required maxLength={120} placeholder="Finish line" /></label>
                <label className="narrow-field">Distance (m)<input name="distanceM" type="number" min={0} placeholder="Optional" /></label>
                <button type="submit" className="secondary">Add checkpoint</button>
              </form>
            </details>
          ) : null}
        </section>
      ))}
      {canManage ? (
        <section className="card" aria-label="Add a race">
          <h3 style={{ marginTop: 0 }}>Add a race</h3>
          <form className="field-row" action={createRace}>
            {ids}
            <label>Race name<input name="name" required maxLength={120} placeholder="10K" /></label>
            <label>
              Short code
              <input name="code" required maxLength={40} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="10k" />
            </label>
            <label className="narrow-field">Distance (m)<input name="distanceM" type="number" min={1} placeholder="10000" /></label>
            <button type="submit">Add race</button>
          </form>
          <span className="hint" style={{ marginTop: 10 }}>The short code uses lowercase letters, digits and hyphens, and cannot be changed later.</span>
        </section>
      ) : null}
    </>
  );
}
