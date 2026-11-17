import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../../../components/format.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import type { ImportBatch, Page, Registration } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { finishImport, importRoster } from "../actions.ts";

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
      <h2>Import roster</h2>
      <p className="muted">
        CSV with <code>bib</code>, <code>email</code> and <code>status</code> columns (optional{" "}
        <code>display_name</code>, <code>race_category</code>). Up to 5 MB and 20,000 rows. The
        whole file is validated first; nothing is imported until you commit.
      </p>
      <form className="inline" action={importRoster}>
        {ids}
        <input type="file" name="file" accept=".csv,text/csv" required aria-label="Roster CSV" />
        <button type="submit">Validate file</button>
      </form>

      {batch ? (
        <section className="card" style={{ marginTop: 16 }}>
          <h3 style={{ marginTop: 0 }}>
            Import <span className="badge">{statusLabel(batch.status)}</span>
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
              <form className="inline" action={finishImport} style={{ marginTop: 10 }}>
                {ids}
                <input type="hidden" name="importId" value={batch.id} />
                <button type="submit" name="intent" value="commit">Commit import</button>
                <button type="submit" name="intent" value="discard" className="secondary">Discard</button>
              </form>
            </>
          ) : null}
        </section>
      ) : null}

      <h2>Registrations</h2>
      {roster.items.length === 0 ? (
        <p className="muted">No registrations yet.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Bib</th><th>Name</th><th>Email</th><th>Race</th><th>Status</th></tr></thead>
            <tbody>
              {roster.items.map((r) => (
                <tr key={r.id}>
                  <td>{r.bibNumber}</td><td>{r.displayName ?? "—"}</td><td>{r.email}</td>
                  <td>{r.raceCategory ?? "—"}</td><td>{statusLabel(r.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {roster.nextCursor ? (
        <p><Link href={`${base}/roster?cursor=${encodeURIComponent(roster.nextCursor)}`}>Next page</Link></p>
      ) : null}
    </>
  );
}
