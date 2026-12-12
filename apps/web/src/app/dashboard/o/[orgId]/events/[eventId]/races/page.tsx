import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusLabel, statusTone } from "../../../../../../../components/format.ts";
import { roleAllows } from "../../../../../../../lib/roles.ts";
import type { Page, Race } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { createCheckpoint, createRace, updateCheckpoint, updateRace } from "../actions.ts";

const distance = (metres: number | null) => (metres === null ? "Distance not set" : `${metres.toLocaleString("en-GB")} m`);

/** P6-008: races and checkpoints, moved from the overview to their own page. */
export default async function RacesPage({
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
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  return (
    <>
      <Flash params={await searchParams} />
      <p className="section-note" style={{ marginTop: 0 }}>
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
