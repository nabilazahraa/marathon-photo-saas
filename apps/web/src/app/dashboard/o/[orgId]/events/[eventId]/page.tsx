import { Flash, type SearchParams } from "../../../../../../components/Flash.tsx";
import { formatDateTime, statusLabel } from "../../../../../../components/format.ts";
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

const NEXT_STATUS: Record<string, { status: string; label: string }[]> = {
  draft: [{ status: "published", label: "Publish" }],
  published: [{ status: "draft", label: "Unpublish" }, { status: "archived", label: "Archive" }],
};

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
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  return (
    <>
      <Flash params={await searchParams} />
      <section className="card">
        <p style={{ marginTop: 0 }}>
          {formatDateTime(event.startsAt, event.timezoneName)} ({event.timezoneName})
          {event.locationLabel ? ` · ${event.locationLabel}` : ""}
        </p>
        <p>Gallery: {event.galleryMode} · Slug: {event.slug}</p>
        {event.brandPrimaryColor ? (
          <p><span className="swatch" style={{ background: event.brandPrimaryColor }} aria-hidden />{event.brandPrimaryColor}</p>
        ) : null}
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
          {event.hasLogo ? <img src={`${base}/branding/logo`} alt="Event logo" style={{ maxHeight: 64 }} /> : null}
          {event.hasCover ? <img src={`${base}/branding/cover`} alt="Event cover" style={{ maxHeight: 120 }} /> : null}
        </div>
        {canManage
          ? (NEXT_STATUS[event.status] ?? []).map((t) => (
              <form key={t.status} className="inline" action={changeEventStatus} style={{ marginRight: 8 }}>
                {ids}
                <input type="hidden" name="status" value={t.status} />
                <button type="submit" className={t.status === "published" ? "" : "secondary"}>{t.label}</button>
              </form>
            ))
          : null}
      </section>

      {canManage ? (
        <>
          <h2>Details</h2>
          <form className="stack" action={updateEvent}>
            {ids}
            <label>Name<input name="name" required maxLength={200} defaultValue={event.name} /></label>
            <label>Slug<input name="slug" required maxLength={63} defaultValue={event.slug} /></label>
            <label>Timezone (IANA)<input name="timezoneName" required maxLength={64} defaultValue={event.timezoneName} /></label>
            <label>
              Start (local time; required to publish)
              <input name="startsAt" type="datetime-local" defaultValue={toLocalInput(event.startsAt, event.timezoneName)} />
            </label>
            <label>Location<input name="locationLabel" maxLength={200} defaultValue={event.locationLabel ?? ""} /></label>
            <label>
              Gallery
              <select name="galleryMode" defaultValue={event.galleryMode}>
                <option value="paid">Paid</option>
                <option value="free">Free</option>
              </select>
            </label>
            <label>Brand colour (#RRGGBB, optional)<input name="brandPrimaryColor" maxLength={7} pattern="#[0-9A-Fa-f]{6}" defaultValue={event.brandPrimaryColor ?? ""} /></label>
            <button type="submit">Save details</button>
          </form>

          <h2>Branding images</h2>
          <form className="inline" action={uploadBranding}>
            {ids}
            <select name="kind" aria-label="Image">
              <option value="logo">Logo</option>
              <option value="cover">Cover</option>
            </select>
            <input type="file" name="file" accept="image/png,image/jpeg,image/webp" required aria-label="Image file" />
            <button type="submit">Upload</button>
          </form>
          <p className="muted">PNG, JPEG or WebP, up to 2 MB.</p>
        </>
      ) : null}

      <h2>Races and checkpoints</h2>
      {races.items.length === 0 ? <p className="muted">No races yet.</p> : null}
      {races.items.map((race) => (
        <section className="card" key={race.id}>
          <h3 style={{ marginTop: 0 }}>
            {race.name} <small className="muted">({race.code})</small>{" "}
            <span className="badge">{statusLabel(race.status)}</span>
          </h3>
          {canManage ? (
            <form className="inline" action={updateRace}>
              {ids}
              <input type="hidden" name="raceId" value={race.id} />
              <input name="name" required maxLength={120} defaultValue={race.name} aria-label="Race name" />
              <input name="distanceM" type="number" min={1} defaultValue={race.distanceM ?? ""} placeholder="Distance (m)" aria-label="Distance in metres" />
              <input name="sortOrder" type="number" defaultValue={race.sortOrder} aria-label="Sort order" />
              <select name="status" defaultValue={race.status} aria-label="Race status">
                <option value="active">Active</option>
                <option value="archived">Archived</option>
              </select>
              <button type="submit" className="secondary">Save race</button>
            </form>
          ) : (
            <p className="muted">{race.distanceM ? `${race.distanceM} m` : "Distance not set"}</p>
          )}
          <ul>
            {race.checkpoints.map((cp) => (
              <li key={cp.id}>
                {canManage ? (
                  <form className="inline" action={updateCheckpoint}>
                    {ids}
                    <input type="hidden" name="checkpointId" value={cp.id} />
                    <input name="name" required maxLength={120} defaultValue={cp.name} aria-label="Checkpoint name" />
                    <input name="distanceM" type="number" min={0} defaultValue={cp.distanceM ?? ""} placeholder="Distance (m)" aria-label="Checkpoint distance" />
                    <input name="sortOrder" type="number" defaultValue={cp.sortOrder} aria-label="Checkpoint order" />
                    <select name="status" defaultValue={cp.status} aria-label="Checkpoint status">
                      <option value="active">Active</option>
                      <option value="archived">Archived</option>
                    </select>
                    <button type="submit" className="secondary">Save</button>
                  </form>
                ) : (
                  <>{cp.name}{cp.distanceM !== null ? ` · ${cp.distanceM} m` : ""} ({cp.status})</>
                )}
              </li>
            ))}
          </ul>
          {canManage && race.status === "active" ? (
            <form className="inline" action={createCheckpoint}>
              {ids}
              <input type="hidden" name="raceId" value={race.id} />
              <input name="name" required maxLength={120} placeholder="New checkpoint" aria-label="New checkpoint name" />
              <input name="distanceM" type="number" min={0} placeholder="Distance (m)" aria-label="New checkpoint distance" />
              <button type="submit" className="secondary">Add checkpoint</button>
            </form>
          ) : null}
        </section>
      ))}
      {canManage ? (
        <form className="inline" action={createRace}>
          {ids}
          <input name="code" required maxLength={40} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="Code, e.g. 10k" aria-label="Race code" />
          <input name="name" required maxLength={120} placeholder="Name" aria-label="Race name" />
          <input name="distanceM" type="number" min={1} placeholder="Distance (m)" aria-label="Race distance" />
          <button type="submit">Add race</button>
        </form>
      ) : null}
    </>
  );
}
