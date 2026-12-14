import Link from "next/link";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import ConfirmButton from "../../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusLabel, statusTone } from "../../../../../../../components/format.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import {
  MAX_ROSTER_SEARCH,
  importImpact,
  importWarning,
  rosterPath,
  rosterSearch,
} from "../../../../../../../lib/roster.ts";
import type { ImportBatch, Page, Registration } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import {
  addRegistration,
  changeRegistrationEmail,
  clearFaceEnrollment,
  finishImport,
  importRoster,
} from "../actions.ts";

export default async function RosterPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  // Owner/admin only: other roles are refused before any roster request is made.
  const { client, org, event } = await requireEvent(orgId, eventId, "roster");
  const query = await searchParams;
  const api = `/v1/organizer/events/${event.id}`;
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  const importId = parseUuid(query.import);
  const cursor = parseUuid(query.cursor) ?? undefined;
  const q = rosterSearch(query.q);
  const [batch, roster] = await Promise.all([
    importId ? load(client.get<ImportBatch>(`${api}/registrations/imports/${importId}`)) : null,
    load(client.get<Page<Registration>>(`${api}/registrations`, { cursor, q })),
  ]);
  const impact = batch?.status === "uploaded" ? importImpact(batch) : null;
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  // Row actions return to the same search and page.
  const view = (
    <>
      {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
      {q ? <input type="hidden" name="q" value={q} /> : null}
    </>
  );
  return (
    <>
      <Flash params={query} />
      <h2 style={{ marginTop: 0 }}>Import roster</h2>
      <p className="section-note">
        CSV with <code>bib</code>, <code>email</code> and <code>status</code> columns (optional{" "}
        <code>display_name</code>, <code>race_category</code>). Up to 5 MB and 20,000 rows. The
        whole file is checked first; nothing is imported until you confirm. A bib already on the
        roster updates that runner: email and status come from the file, and a blank name or race
        keeps the current value. Runners sign in with their email alone, so each runner needs their
        own email: an email used twice in the file, or held by another runner on the roster, is
        refused.
      </p>
      <form className="field-row" action={importRoster} style={{ maxWidth: 640 }}>
        {ids}
        <label>Roster CSV file<input type="file" name="file" accept=".csv,text/csv" required /></label>
        <button type="submit">Check file</button>
      </form>

      {batch ? (
        <section className="card" style={{ marginTop: 16 }}>
          <h3 style={{ marginTop: 0 }}>
            Import check <span className={`badge ${statusTone(batch.status)}`}>{statusLabel(batch.status)}</span>
          </h3>
          <p>{batch.acceptedCount} rows accepted · {batch.rejectedCount} rows rejected</p>
          {impact ? (
            <p>
              {impact.added} new {impact.added === 1 ? "runner" : "runners"} · {impact.updated}{" "}
              {impact.updated === 1 ? "runner" : "runners"} already on the roster changed by the file
              {impact.emailChanges > 0 ? (
                <>
                  {" "}· <strong>{impact.emailChanges} email {impact.emailChanges === 1 ? "change" : "changes"}</strong>
                </>
              ) : null}
              {impact.signInEnds > 0 ? (
                <>
                  {" "}· <strong>{impact.signInEnds} active {impact.signInEnds === 1 ? "runner" : "runners"} withdrawn</strong>
                </>
              ) : null}
            </p>
          ) : null}
          {batch.errors.length > 0 ? (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Row</th><th>Problems</th></tr></thead>
                <tbody>
                  {batch.errors.slice(0, 200).map((e) => (
                    <tr key={e.rowNumber}><td>{e.rowNumber}</td><td>{e.codes.join(", ")}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {batch.status === "uploaded" && impact?.tooManyChanges ? (
            <p role="alert">
              This file changes the email or status of more than 1,000 runners already on the roster, which is more
              than one import may do. Discard it and split it into smaller files.
            </p>
          ) : null}
          {batch.status === "uploaded" ? (
            <>
              <h4>Preview (first {batch.preview.length} rows)</h4>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Row</th><th>Bib</th><th>Email</th><th>Name</th><th>Race</th><th>Status</th></tr></thead>
                  <tbody>
                    {batch.preview.map((row) => (
                      <tr key={row.rowNumber}>
                        <td>{row.rowNumber}</td><td>{row.bibNumber}</td><td>{row.email}</td>
                        <td>{row.displayName ?? "—"}</td><td>{row.raceCategory ?? "—"}</td><td>{row.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <form className="actions" action={finishImport} style={{ marginTop: 10 }}>
                {ids}
                <input type="hidden" name="importId" value={batch.id} />
                {impact ? <input type="hidden" name="impact" value={impact.token} /> : null}
                {!impact || impact.tooManyChanges ? null : impact.emailChanges > 0 || impact.signInEnds > 0 ? (
                  <ConfirmButton name="intent" value="commit" confirm={importWarning(impact)}>
                    Import {batch.acceptedCount} rows
                  </ConfirmButton>
                ) : (
                  <button type="submit" name="intent" value="commit">Import {batch.acceptedCount} rows</button>
                )}
                <ConfirmButton name="intent" value="discard" className="secondary" confirm="Discard this file? Nothing from it will be imported.">Discard</ConfirmButton>
              </form>
            </>
          ) : null}
        </section>
      ) : null}

      <details className="card" id="add-runner" style={{ marginTop: 16 }}>
        <summary><strong>Add a runner</strong></summary>
        <p className="section-note">
          For a runner missing from the roster. The same checks as a CSV row apply; a bib already on the
          roster is refused.
        </p>
        <form action={addRegistration} className="field-row" style={{ maxWidth: 720 }}>
          {ids}
          <label>Bib<input name="bibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]{0,31}" autoComplete="off" /></label>
          <label>Email<input type="email" name="email" required maxLength={320} autoComplete="off" /></label>
          <label>Name (optional)<input name="displayName" maxLength={200} autoComplete="off" /></label>
          <label>Race (optional)<input name="raceCategory" maxLength={120} autoComplete="off" /></label>
          <label>
            Status
            <select name="status" defaultValue="active">
              <option value="active">Active</option>
              <option value="withdrawn">Withdrawn</option>
            </select>
          </label>
          <button type="submit">Add runner</button>
        </form>
      </details>

      <h2>Registrations</h2>
      <form className="field-row" method="get" action={`${base}/roster`} role="search" style={{ maxWidth: 640 }}>
        <label>
          Search by bib, name or email
          <input type="search" name="q" defaultValue={q ?? ""} maxLength={MAX_ROSTER_SEARCH} autoComplete="off" />
        </label>
        <button type="submit">Search</button>
        {q ? <Link className="button button-outline" href={`${base}/roster`}>Clear search<LinkPending /></Link> : null}
      </form>
      {roster.items.length === 0 ? (
        q ? (
          <div className="empty-state compact"><h3>No runners match</h3><p>Try part of the bib, name or email, or clear the search.</p></div>
        ) : (
          <div className="empty-state compact"><h3>No runners yet</h3><p>Import a roster CSV or add a runner above to add this event’s registered runners.</p></div>
        )
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Bib</th><th>Name</th><th>Email</th><th>Race</th><th>Status</th></tr></thead>
            <tbody>
              {roster.items.map((r) => (
                <tr key={r.id}>
                  <td>{r.bibNumber}</td><td>{r.displayName ?? "—"}</td>
                  <td>
                    {r.email}
                    <details className="inline-edit">
                      <summary>Correct email<span className="visually-hidden"> for bib {r.bibNumber}</span></summary>
                      <form action={changeRegistrationEmail} className="field-row">
                        {ids}
                        <input type="hidden" name="registrationId" value={r.id} />
                        {view}
                        <label>
                          New email for bib {r.bibNumber}
                          <input type="email" name="email" required maxLength={320} autoComplete="off" />
                        </label>
                        <ConfirmButton confirm="Correct this email? The runner is signed out, any sign-in codes already sent stop working, their face search consent and enrolled face are cleared, and photos found by face are hidden until the runner enrols again.">
                          Save email
                        </ConfirmButton>
                      </form>
                    </details>
                    <form action={clearFaceEnrollment} className="inline-edit">
                      {ids}
                      <input type="hidden" name="registrationId" value={r.id} />
                      {view}
                      <ConfirmButton className="secondary" confirm="Clear this runner's enrolled face? Do this only when the runner asks. Their selfie face stops working for face search and is deleted by the cleanup job, and they can enrol a new one; their consent and photos already found stay.">
                        Clear enrolled face<span className="visually-hidden"> for bib {r.bibNumber}</span>
                      </ConfirmButton>
                    </form>
                  </td>
                  <td>{r.raceCategory ?? "—"}</td><td><span className={`badge ${statusTone(r.status)}`}>{statusLabel(r.status)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cursor || roster.nextCursor ? (
        <p className="pager">
          {cursor ? <Link className="button button-outline" href={rosterPath(base, { q })}>First page<LinkPending /></Link> : null}
          {roster.nextCursor ? (
            <Link className="button button-outline" href={rosterPath(base, { q, cursor: roster.nextCursor })}>Next page<LinkPending /></Link>
          ) : null}
        </p>
      ) : null}
    </>
  );
}
