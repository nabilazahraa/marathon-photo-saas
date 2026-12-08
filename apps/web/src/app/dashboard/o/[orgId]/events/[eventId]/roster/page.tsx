import Link from "next/link";
import ConfirmButton from "../../../../../../../components/ConfirmButton.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusLabel, statusTone } from "../../../../../../../components/format.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import type { ImportBatch, Page, Registration } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { changeRegistrationEmail, clearFaceEnrollment, finishImport, importRoster } from "../actions.ts";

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
  const [batch, roster] = await Promise.all([
    importId ? load(client.get<ImportBatch>(`${api}/registrations/imports/${importId}`)) : null,
    load(client.get<Page<Registration>>(`${api}/registrations`, { cursor })),
  ]);
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  return (
    <>
      <Flash params={query} />
      <h2 style={{ marginTop: 0 }}>Import roster</h2>
      <p className="section-note">
        CSV with <code>bib</code>, <code>email</code> and <code>status</code> columns (optional{" "}
        <code>display_name</code>, <code>race_category</code>). Up to 5 MB and 20,000 rows. The
        whole file is checked first; nothing is imported until you confirm.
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
                <button type="submit" name="intent" value="commit">Import {batch.acceptedCount} rows</button>
                <ConfirmButton name="intent" value="discard" className="secondary" confirm="Discard this file? Nothing from it will be imported.">Discard</ConfirmButton>
              </form>
            </>
          ) : null}
        </section>
      ) : null}

      <h2>Registrations</h2>
      {roster.items.length === 0 ? (
        <div className="empty-state compact"><h3>No runners yet</h3><p>Import a roster CSV above to add this event’s registered runners.</p></div>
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
                        {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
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
                      {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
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
          {cursor ? <Link className="button button-outline" href={`${base}/roster`}>First page</Link> : null}
          {roster.nextCursor ? (
            <Link className="button button-outline" href={`${base}/roster?cursor=${encodeURIComponent(roster.nextCursor)}`}>Next page</Link>
          ) : null}
        </p>
      ) : null}
    </>
  );
}
