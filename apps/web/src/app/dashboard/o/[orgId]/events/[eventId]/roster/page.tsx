import Link from "next/link";
import type { ReactNode } from "react";
import { ConfirmDialog } from "../../../../../../../components/ConfirmDialog.tsx";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusLabel } from "../../../../../../../components/format.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { NOTICES } from "../../../../../../../lib/notices.ts";
import {
  MAX_ROSTER_SEARCH,
  activeRaceCodes,
  count,
  groupProblems,
  importImpact,
  importStage,
  importSteps,
  importWarningParts,
  pageLine,
  problemWording,
  raceRule,
  rosterPath,
  rosterSearch,
  rowsText,
  runnerTag,
  upToDate,
  type StepState,
} from "../../../../../../../lib/roster.ts";
import type { ImportBatch, Page, Race, Registration } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import {
  addRegistration,
  changeRegistrationEmail,
  clearFaceEnrollment,
  finishImport,
  importRoster,
} from "../actions.ts";
import "./roster.css";

/** The rows of a failed check listed in full under the grouped problems. */
const LISTED_ROWS = 200;

const STEPS = [
  { name: "Choose the CSV", note: "Up to 5 MB, 20,000 rows" },
  { name: "Check it", note: "Nothing is imported yet" },
  { name: "Import", note: "You confirm what changes" },
] as const;

const STEP_SAID: Record<StepState, string> = { now: "now", done: "done", next: "not yet", bad: "problems found", off: "discarded" };

function Ico({ d }: { d: string }) {
  return (
    <svg className="hm-ros-ico" viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
const TICK = "m5 12 5 5 9-10";
const PLUS = "M12 5v14M5 12h14";
const MINUS = "M5 12h14";
const SEARCH = "m20 20-4.2-4.2M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Z";
const CROSS = "M6 6l12 12M18 6 6 18";
const WARN = "M12 4 2.5 20h19L12 4Zm0 6v4m0 3v.01";

/**
 * P6-023: the roster, rebuilt from the approved round 19 boards (StaffEventRoster*). The import
 * (check, then import or discard), adding a runner, the email correction, clearing an enrolled
 * face, the search and the paging keep their server actions, form fields and checks.
 */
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
  const runnerId = parseUuid(query.runner);
  // Runners redesign (22 Dec 2026): the import and the add form open on request, kept in the URL.
  const panel = query.panel === "import" || query.panel === "add" ? query.panel : null;
  const [batch, roster, races] = await Promise.all([
    importId ? load(client.get<ImportBatch>(`${api}/registrations/imports/${importId}`)) : null,
    load(client.get<Page<Registration>>(`${api}/registrations`, { cursor, q })),
    // The race codes only word the file guide; without them it says so in general terms.
    client.get<Page<Race>>(`${api}/races`).catch(() => null),
  ]);
  const raceCodes = activeRaceCodes(races);
  const stage = importStage(batch);
  const steps = importSteps(stage);
  const impact = batch?.status === "uploaded" ? importImpact(batch) : null;
  const ids = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  // Runner actions return to the same search, page and open runner.
  const view = (
    <>
      {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
      {q ? <input type="hidden" name="q" value={q} /> : null}
    </>
  );
  const open = runnerId ? (roster.items.find((r) => r.id === runnerId && r.status !== "deleted") ?? null) : null;
  const failedCheck = query.notice === "import_failed";
  const justAdded = typeof query.notice === "string" && query.notice === "runner_added" && q !== undefined;

  const guide = (
    <div className="hm-ros-spec">
      <h3>What the file needs</h3>
      <p>
        <a className="hm-link" href="/templates/runner-list-template.csv" download="runner-list-template.csv">
          Download the CSV template
        </a>{" "}
        with these column headings, then add one row per runner.
      </p>
      <table>
        <thead>
          <tr><th scope="col">Column</th><th scope="col">Needed</th><th scope="col">What goes in it</th></tr>
        </thead>
        <tbody>
          <tr>
            <td><code className="hm-ros-col">bib</code><span className="hm-ros-aka">or bib_number, bib_no</span></td>
            <td className="hm-ros-req">Required</td><td>Letters, digits and hyphens, up to 32</td>
          </tr>
          <tr>
            <td><code className="hm-ros-col">email</code><span className="hm-ros-aka">or email_address, registered_email</span></td>
            <td className="hm-ros-req">Required</td><td>One per runner: it is how they sign in</td>
          </tr>
          <tr>
            <td><code className="hm-ros-col">status</code><span className="hm-ros-aka">or registration_status</span></td>
            <td className="hm-ros-req">Required</td><td>active or withdrawn</td>
          </tr>
          <tr>
            <td><code className="hm-ros-col">display_name</code><span className="hm-ros-aka">or participant_name, participant_display_name</span></td>
            <td>Optional</td><td>Up to 200 characters</td>
          </tr>
          <tr>
            <td><code className="hm-ros-col">race_category</code><span className="hm-ros-aka">or category</span></td>
            <td>Optional</td><td>{raceRule(raceCodes)}</td>
          </tr>
        </tbody>
      </table>
      <p>
        <span className="hm-ros-stop">Any other column stops the file.</span> Columns named registration_id,
        guardian_reference, voucher_code, purchase_voucher_code or starting with consent are ignored. An event_id
        column may stay if every row holds this event’s id.
      </p>
      <p>
        A bib already on the roster updates that runner: email and status come from the file, a blank name or race
        keeps theirs, and a disputed runner keeps their status.
      </p>
    </div>
  );
  const guideFolded = (
    <details className="hm-ros-fold">
      <summary>
        <span className="hm-ros-fold__closed"><Ico d={PLUS} /></span>
        <span className="hm-ros-fold__open"><Ico d={MINUS} /></span>
        What the file needs
      </summary>
      {guide}
    </details>
  );
  const drop = (label: string) => (
    <form className="hm-ros-drop" action={importRoster}>
      {ids}
      <label className="hm-ros-field">
        <span>{label}</span>
        <input type="file" name="file" accept=".csv,text/csv" required />
      </label>
      <button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Check file</button>
      <a className="hm-link hm-ros-drop__tpl" href="/templates/runner-list-template.csv" download="runner-list-template.csv">
        Download the CSV template
      </a>
      {stage === "choose" ? (
        <p className="hm-ros-drop__note">
          One row with a problem stops the whole file, and the check lists every problem so you can fix them all at
          once.
        </p>
      ) : null}
    </form>
  );
  const stepBar = (
    <ol className="hm-ros-steps" aria-label="Import steps">
      {STEPS.map((step, i) => {
        const state = steps[i] ?? "next";
        return (
          <li key={step.name} className={`is-${state}`}>
            <span className="hm-ros-steps__mark" aria-hidden="true">
              {state === "done" ? <Ico d={TICK} /> : state === "bad" ? "!" : i + 1}
            </span>
            <strong>{step.name}<span className="visually-hidden"> ({STEP_SAID[state]})</span></strong>
            <span>{step.note}</span>
          </li>
        );
      })}
    </ol>
  );

  let importBody: ReactNode;
  if (batch && stage === "check") {
    const left = impact ? upToDate(batch.acceptedCount, impact) : null;
    const risky = impact !== null && (impact.emailChanges > 0 || impact.signInEnds > 0);
    importBody = (
      <>
        <p className="hm-ros-checkhead">
          <strong>
            The file is ready: {count(batch.acceptedCount)} {batch.acceptedCount === 1 ? "row" : "rows"} accepted,{" "}
            {batch.rejectedCount === 0 ? "none" : count(batch.rejectedCount)} rejected
          </strong>
        </p>
        {impact ? (
          <ul className="hm-ros-ledger" aria-label="What importing does">
            <li>
              <span className="hm-ros-ledger__n">{count(impact.added)}</span>
              <span className="hm-ros-ledger__what">{impact.added === 1 ? "new runner" : "new runners"}</span>
              <span className="hm-ros-ledger__then">Added to the roster. Active ones can sign in with their email.</span>
            </li>
            <li>
              <span className="hm-ros-ledger__n">{count(impact.updated)}</span>
              <span className="hm-ros-ledger__what">{impact.updated === 1 ? "runner changed" : "runners changed"}</span>
              <span className="hm-ros-ledger__then">
                Already on the roster. Email and status come from the file; a blank name or race keeps theirs.
              </span>
            </li>
            <li className={impact.emailChanges > 0 ? "is-sub is-warn" : "is-sub is-zero"}>
              <span className="hm-ros-ledger__n">{count(impact.emailChanges)}</span>
              <span className="hm-ros-ledger__what">of these {impact.emailChanges === 1 ? "changes" : "change"} email</span>
              <span className="hm-ros-ledger__then">
                Each is signed out, sign-in codes already sent stop working, their face search consent and enrolled
                face are cleared, and photos found by face are hidden until they enrol again.
              </span>
            </li>
            <li className={impact.signInEnds > 0 ? "is-sub is-warn" : "is-sub is-zero"}>
              <span className="hm-ros-ledger__n">{count(impact.signInEnds)}</span>
              <span className="hm-ros-ledger__what">of these {impact.signInEnds === 1 ? "is" : "are"} withdrawn</span>
              <span className="hm-ros-ledger__then">
                Active runners who can no longer sign in, and whose enrolled face stops working.
              </span>
            </li>
            {left !== null ? (
              <li className={left === 0 ? "is-zero" : undefined}>
                <span className="hm-ros-ledger__n">{count(left)}</span>
                <span className="hm-ros-ledger__what">already up to date</span>
                <span className="hm-ros-ledger__then">On the roster and unchanged by the file.</span>
              </li>
            ) : null}
          </ul>
        ) : null}
        {batch.preview.length > 0 ? (
          <div className="hm-ros-wrap">
            <table className="hm-ros-tbl hm-ros-preview">
              <caption>The first {batch.preview.length === 1 ? "row" : `${count(batch.preview.length)} rows`} of the file</caption>
              <thead>
                <tr><th scope="col">Row</th><th scope="col">Bib</th><th scope="col">Email</th><th scope="col">Name</th><th scope="col">Race</th><th scope="col">Status</th></tr>
              </thead>
              <tbody>
                {batch.preview.map((row) => (
                  <tr key={row.rowNumber}>
                    <td>{row.rowNumber}</td>
                    <td>{row.bibNumber ?? <span className="hm-ros-none">Not given</span>}</td>
                    <td>{row.email ?? <span className="hm-ros-none">Not given</span>}</td>
                    <td>{row.displayName ?? <span className="hm-ros-none">Not given</span>}</td>
                    <td>{row.raceCategory ?? <span className="hm-ros-none">Not given</span>}</td>
                    <td>{row.status ?? <span className="hm-ros-none">Not given</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {impact?.tooManyChanges ? (
          <p className="hm-ros-alert" role="alert">
            <Ico d={WARN} />
            <span>
              This file changes the email or status of more than 1,000 runners already on the roster, which is more
              than one import may do. Discard it and split it into smaller files.
            </span>
          </p>
        ) : null}
        <div className="hm-ros-decide">
          {impact && !impact.tooManyChanges ? (
            <form action={finishImport} className="hm-ros-commit">
              {ids}
              <input type="hidden" name="importId" value={batch.id} />
              <input type="hidden" name="impact" value={impact.token} />
              <input type="hidden" name="intent" value="commit" />
              {risky ? (
                <ConfirmDialog
                  label={`Import ${count(batch.acceptedCount)} rows`}
                  title="Import this file?"
                  body={`${count(impact.added)} new ${impact.added === 1 ? "runner" : "runners"}, ${count(impact.updated)} changed. Of those changed:`}
                  points={importWarningParts(impact)}
                  className="hm-btn hm-btn--primary hm-btn--small"
                />
              ) : (
                <button type="submit" className="hm-btn hm-btn--primary hm-btn--small">
                  Import {count(batch.acceptedCount)} rows
                </button>
              )}
            </form>
          ) : null}
          <form action={finishImport}>
            {ids}
            <input type="hidden" name="importId" value={batch.id} />
            <input type="hidden" name="intent" value="discard" />
            <ConfirmDialog
              label="Discard"
              title="Discard this file?"
              body="Nothing from it will be imported."
              className="hm-ros-plain"
            />
          </form>
          <p>
            {impact
              ? "Nothing has changed yet. If the roster changes before you import, check the file again."
              : "This check did not say what importing would change, so it can’t be imported. Discard it and check the file again."}
          </p>
        </div>
      </>
    );
  } else if (batch && stage === "unreadable") {
    const codes = [...new Set(batch.errors.flatMap((e) => e.codes))];
    importBody = (
      <>
        <h3 className="hm-ros-bad">The file could not be read, so nothing was imported</h3>
        <ul className="hm-ros-filebad">
          {codes.map((code) => {
            const w = problemWording(code, raceCodes);
            return (
              <li key={code}>
                <strong>{w.problem}</strong>
                <span>{w.fix}</span>
              </li>
            );
          })}
        </ul>
        {drop("The fixed CSV file")}
      </>
    );
  } else if (batch && stage === "failed") {
    const groups = groupProblems(batch.errors, raceCodes);
    const listed = batch.errors.length < batch.rejectedCount;
    importBody = (
      <>
        <p className="hm-ros-checkhead">
          <strong>
            {count(batch.rejectedCount)} {batch.rejectedCount === 1 ? "row has" : "rows have"} problems, so nothing was
            imported
          </strong>
          <span>
            {batch.acceptedCount > 0 ? `${count(batch.acceptedCount)} ${batch.acceptedCount === 1 ? "row was" : "rows were"} fine. ` : ""}
            A row can have more than one problem.
            {listed ? ` The check lists the first ${count(batch.errors.length)} rows with problems.` : ""}
          </span>
        </p>
        {groups.length > 0 ? (
          <div className="hm-ros-wrap">
            <table className="hm-ros-probs">
              <caption className="visually-hidden">Problems found, with their rows</caption>
              <thead>
                <tr><th scope="col">Problem</th><th scope="col">Rows</th><th scope="col">How to fix it</th></tr>
              </thead>
              <tbody>
                {groups.map((g) => (
                  <tr key={g.code}>
                    <td>{g.problem}</td>
                    <td>{rowsText(g.rows)}</td>
                    <td>{g.fix}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {batch.errors.length > 0 ? (
          <details className="hm-ros-fold">
            <summary>
              <span className="hm-ros-fold__closed"><Ico d={PLUS} /></span>
              <span className="hm-ros-fold__open"><Ico d={MINUS} /></span>
              Every row with a problem ({count(batch.rejectedCount)})
            </summary>
            <div className="hm-ros-wrap">
              <table className="hm-ros-tbl hm-ros-rows">
                <caption className="visually-hidden">Every row with a problem</caption>
                <thead><tr><th scope="col">Row</th><th scope="col">Problems</th></tr></thead>
                <tbody>
                  {batch.errors.slice(0, LISTED_ROWS).map((e) => (
                    <tr key={e.rowNumber}>
                      <td>{e.rowNumber}</td>
                      <td>{e.codes.map((code) => problemWording(code, raceCodes).problem).join("; ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {batch.errors.length > LISTED_ROWS ? (
              <p className="hm-ros-muted">The first {LISTED_ROWS} rows are listed here; the problems above count every row the check lists.</p>
            ) : null}
          </details>
        ) : null}
        {drop("The fixed CSV file")}
      </>
    );
  } else if (batch && stage === "imported") {
    importBody = (
      <>
        <p className="hm-ros-checkhead">
          <strong>Imported: {count(batch.acceptedCount)} {batch.acceptedCount === 1 ? "row" : "rows"}</strong>
        </p>
        <p className="hm-ros-muted">Check another file to change the roster again.</p>
        {drop("Roster CSV file")}
      </>
    );
  } else if (batch && stage === "discarded") {
    importBody = (
      <>
        <p className="hm-ros-checkhead"><strong>Discarded: nothing from this file was imported</strong></p>
        {drop("Roster CSV file")}
      </>
    );
  } else {
    importBody = drop("Roster CSV file");
  }
  const importNote =
    stage === "check" ? "Nothing has changed yet" : stage === "failed" || stage === "unreadable" || stage === "discarded" ? "Nothing was imported" : stage === "imported" ? "The roster was updated" : "The whole file is checked first";

  const line = pageLine(roster.items, q !== undefined);
  const heads = (
    <tr>
      <th scope="col">Bib</th><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Race</th>
      <th scope="col">Status</th><th scope="col"><span className="visually-hidden">Actions</span></th>
    </tr>
  );

  const empty = roster.items.length === 0 && !q && !cursor;
  // The import opens on request, while a file is being checked or was just handled, and on an empty roster.
  const importOpen = panel === "import" || stage !== "choose" || empty;
  const addOpen = panel === "add";
  const closeHref = rosterPath(base, { q, cursor });
  const importSection = importOpen ? (
    <section className="hm-ros-sec hm-ros-sec--import" id="import" aria-labelledby="import-title">
      <div className="hm-ros-sec__head">
        <h2 id="import-title">Import runners from a CSV</h2>
        <p>{importNote}</p>
        {stage === "choose" && !empty ? (
          <Link className="hm-ros-plain" href={closeHref}>Close<LinkPending /></Link>
        ) : null}
      </div>
      <div className="hm-ros-imp__main">
        {stepBar}
        {importBody}
      </div>
      {guideFolded}
    </section>
  ) : null;

  return (
    <div className="hm hm-ros">
      <div className="hm-ros-lede">
        <p>The runners who can find their photos. Each signs in with their own email.</p>
        <div className="hm-ros-lede__actions">
          {/* One main action a screen: while the import is open, its own button leads. */}
          {importOpen ? null : (
            <Link className="hm-btn hm-btn--primary hm-btn--small" href={`${base}/roster?panel=import#import`}>Import runners<LinkPending /></Link>
          )}
          <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`${base}/roster?panel=add#add-runner`}>Add a runner<LinkPending /></Link>
        </div>
      </div>
      {/* A failed check is a notice in the app's codes but reads as a problem (round 19). */}
      <Flash params={failedCheck ? { ...query, notice: undefined } : query} />
      {failedCheck ? <p className="flash error" role="alert">{NOTICES.import_failed}</p> : null}

      {importSection}

      <section className="hm-ros-sec" aria-labelledby="runners-title">
        {/* The page heading already says Runners; the list keeps a heading for screen readers. */}
        <h2 id="runners-title" className="visually-hidden">Runner list</h2>
        <form className="hm-ros-tools" method="get" action={`${base}/roster`} role="search">
          <label className="hm-ros-search">
            <span>Search by bib, name or email</span>
            <input type="search" name="q" defaultValue={q ?? ""} maxLength={MAX_ROSTER_SEARCH} autoComplete="off" />
            <Ico d={SEARCH} />
          </label>
          <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Search</button>
          {q ? <Link className="hm-ros-plain" href={`${base}/roster`}>Clear search<LinkPending /></Link> : null}
        </form>

        {addOpen ? (
          <div id="add-runner" className="hm-ros-add__body hm-ros-addcard">
            <div className="hm-ros-addcard__head">
              <h3>Add a runner</h3>
              <Link className="hm-ros-plain" href={closeHref}>Cancel<LinkPending /></Link>
            </div>
            <p>For a runner missing from the list. The same checks as a CSV row apply; a bib already on the list is refused.</p>
            <form action={addRegistration} className="hm-ros-frow">
              {ids}
              <label className="hm-ros-field hm-ros-field--n">
                <span>Bib</span>
                <input name="bibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]{0,31}" autoComplete="off" />
              </label>
              <label className="hm-ros-field">
                <span>Email</span>
                <input type="email" name="email" required maxLength={320} autoComplete="off" />
              </label>
              <label className="hm-ros-field">
                <span>Name (optional)</span>
                <input name="displayName" maxLength={200} autoComplete="off" />
              </label>
              <label className="hm-ros-field hm-ros-field--n">
                <span>Race (optional)</span>
                <input name="raceCategory" maxLength={120} autoComplete="off" list={raceCodes && raceCodes.length > 0 ? "hm-ros-races" : undefined} />
              </label>
              {raceCodes && raceCodes.length > 0 ? (
                <datalist id="hm-ros-races">
                  {raceCodes.map((code) => <option key={code} value={code} />)}
                </datalist>
              ) : null}
              <label className="hm-ros-field hm-ros-field--n">
                <span>Status</span>
                <select name="status" defaultValue="active">
                  <option value="active">Active</option>
                  <option value="withdrawn">Withdrawn</option>
                </select>
              </label>
              <button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Add runner</button>
            </form>
          </div>
        ) : null}

        {roster.items.length === 0 ? (
          q ? (
            <div className="hm-state">
              <h3>No runners match</h3>
              <p>Try part of the bib, name or email, or clear the search.</p>
            </div>
          ) : (
            <div className="hm-state">
              <h3>No runners yet</h3>
              <p>Import your registration list above, or add runners one at a time.</p>
            </div>
          )
        ) : (
          <>
            <div className="hm-ros-pager">
              <p>{line}</p>
              {cursor || roster.nextCursor ? (
                <div className="hm-ros-pager__btns">
                  {cursor ? <Link className="hm-ros-plain" href={rosterPath(base, { q })}>First page<LinkPending /></Link> : null}
                  {roster.nextCursor ? (
                    <Link className="hm-ros-plain" href={rosterPath(base, { q, cursor: roster.nextCursor })}>Next page<LinkPending /></Link>
                  ) : null}
                </div>
              ) : null}
            </div>
            <div className={open ? "hm-ros-runwrap hm-ros-runwrap--open" : "hm-ros-runwrap"}>
              <div className="hm-ros-runcol">
                {/* The column heads stay in view above the scrolling list; the real heads are inside it. */}
                <div className="hm-ros-runhead" aria-hidden="true">
                  <table className="hm-ros-tbl hm-ros-runners">
                    <thead>
                      <tr><th>Bib</th><th>Name</th><th>Email</th><th>Race</th><th>Status</th><th /></tr>
                    </thead>
                  </table>
                </div>
                <div className="hm-ros-runlist" tabIndex={0} role="region" aria-label="Runners on this page">
                  <table className="hm-ros-tbl hm-ros-runners">
                    <caption className="visually-hidden">Runners on the roster, by bib</caption>
                    <thead className="hm-ros-srhead">{heads}</thead>
                    <tbody>
                      {roster.items.map((r) => {
                        const tag = runnerTag(r.status);
                        const deleted = r.status === "deleted";
                        const classes = [
                          r.status === "withdrawn" || deleted ? "is-off" : "",
                          open?.id === r.id ? "is-sel" : "",
                          justAdded && r.bibNumber === q ? "is-new" : "",
                        ].filter(Boolean).join(" ");
                        return (
                          <tr key={r.id} className={classes || undefined}>
                            <td><span className="hm-ros-bib">{r.bibNumber}</span></td>
                            <td>{deleted ? <span className="hm-ros-none">Not shown</span> : r.displayName ?? <span className="hm-ros-none">No name</span>}</td>
                            <td>{deleted ? <span className="hm-ros-none">Not shown</span> : r.email}</td>
                            <td>{r.raceCategory ? <span className="hm-ros-tag hm-ros-tag--race">{r.raceCategory}</span> : <span className="hm-ros-none">No race</span>}</td>
                            <td>
                              {tag ? (
                                <span className={r.status === "disputed" ? "hm-ros-tag hm-ros-tag--warn" : "hm-ros-tag hm-ros-tag--off"}>{tag}</span>
                              ) : (
                                statusLabel(r.status)
                              )}
                            </td>
                            <td>
                              {deleted ? (
                                <span className="hm-ros-none">No changes</span>
                              ) : (
                                <Link
                                  className="hm-ros-plain hm-ros-plain--row"
                                  href={`${rosterPath(base, { q, cursor, runner: r.id })}#manage`}
                                  aria-current={open?.id === r.id ? "true" : undefined}
                                >
                                  Manage<span className="visually-hidden"> bib {r.bibNumber}</span>
                                  <LinkPending />
                                </Link>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
              {open ? (
                <aside className="hm-ros-panel" id="manage" aria-labelledby="manage-title">
                  <div className="hm-ros-panel__head">
                    <div>
                      <h3 id="manage-title" className="hm-ros-panel__bib">Bib {open.bibNumber}</h3>
                      <p>{open.displayName ?? <span className="hm-ros-none">No name</span>}</p>
                    </div>
                    <Link className="hm-ros-plain hm-ros-plain--icon" href={rosterPath(base, { q, cursor })} aria-label={`Close bib ${open.bibNumber}`}>
                      <Ico d={CROSS} />
                      <LinkPending />
                    </Link>
                  </div>
                  <dl className="hm-ros-facts">
                    <div><dt>Email</dt><dd>{open.email}</dd></div>
                    <div><dt>Race</dt><dd>{open.raceCategory ?? <span className="hm-ros-none">No race</span>}</dd></div>
                    <div><dt>Status</dt><dd>{statusLabel(open.status)}</dd></div>
                  </dl>
                  <div className="hm-ros-panel__part">
                    <h4>Correct the email</h4>
                    <p>
                      Correcting it signs the runner out, stops sign-in codes already sent, clears their face search
                      consent and enrolled face, and hides photos found by face until they enrol again.
                    </p>
                    <form action={changeRegistrationEmail} className="hm-ros-panel__form">
                      {ids}
                      <input type="hidden" name="registrationId" value={open.id} />
                      <input type="hidden" name="runner" value={open.id} />
                      {view}
                      <label className="hm-ros-field">
                        <span>New email for bib {open.bibNumber}</span>
                        <input type="email" name="email" required maxLength={320} autoComplete="off" />
                      </label>
                      <div>
                        <ConfirmDialog
                          label="Save email"
                          title="Correct this email?"
                          body={`This changes the email for bib ${open.bibNumber}.`}
                          points={[
                            "The runner is signed out, and any sign-in codes already sent stop working.",
                            "Their face search consent and enrolled face are cleared.",
                            "Photos found by face are hidden until the runner enrols again.",
                          ]}
                          className="hm-btn hm-btn--secondary hm-btn--small"
                        />
                      </div>
                    </form>
                  </div>
                  <div className="hm-ros-panel__part">
                    <h4>Clear the enrolled face</h4>
                    <p>
                      Only when the runner asks. Their selfie face stops working for face search and is deleted by the
                      cleanup job, and they can enrol a new one. Their consent and the photos already found stay.
                    </p>
                    <form action={clearFaceEnrollment} className="hm-ros-clear">
                      {ids}
                      <input type="hidden" name="registrationId" value={open.id} />
                      <input type="hidden" name="runner" value={open.id} />
                      {view}
                      <ConfirmDialog
                        label="Clear enrolled face"
                        title="Clear this runner’s enrolled face?"
                        body="Do this only when the runner asks. Their selfie face stops working for face search and is deleted by the cleanup job, and they can enrol a new one; their consent and photos already found stay."
                        className="hm-ros-plain hm-ros-plain--danger"
                      />
                    </form>
                  </div>
                </aside>
              ) : null}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
