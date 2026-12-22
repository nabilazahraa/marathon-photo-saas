"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { MAX_FILES, type UploadBatch, type UploadSession } from "../lib/upload-contract.ts";
import { sessionState, type UploadRow } from "../lib/upload-engine.ts";
import {
  FILTERS,
  SELECTION_MESSAGE,
  PHOTO_NEEDS,
  STEPS,
  batchLedger,
  batchStep,
  earlierBatch,
  failureOf,
  filterCounts,
  filterRows,
  formatCount as count,
  noticeFor,
  pageLine,
  plural,
  reasonGroups,
  rowView,
  selectionLines,
  sendTotals,
  sizeLabel,
  tooManyChosen,
  windowBar,
  type EventSoFarLine,
  type Filter,
  type Selection,
} from "../lib/upload-page.ts";

/** P6-025: what the page knows; built from the upload engine by UploadPanel. */
export interface UploadModel {
  /** False until the engine exists in the browser. */
  loaded: boolean;
  initError: string;
  ready: boolean;
  open: boolean;
  rows: UploadRow[];
  batch: UploadBatch | null;
  /** Sessions of this batch from another tab or device (no local file). */
  remote: UploadSession[];
  running: boolean;
  selecting: boolean;
  busy: boolean;
  canSeal: boolean;
  canNewBatch: boolean;
  capacityUsed: number;
  message: string;
  selection: Selection | null;
  selectionIssues: readonly { name: string; size: number; reason: string }[];
  /** How many files were chosen last, for the "more than 2,000" and "checking" lines. */
  chosen: number;
  previousBatches: UploadBatch[];
  /** When each earlier batch moved there (this browser's note), by batch id. */
  previousTimes: Readonly<Record<string, number>>;
  reviewingPrevious: boolean;
  cancelling: ReadonlySet<string>;
}

export interface UploadActions {
  select(files: File[]): void;
  start(ids?: string[]): void;
  pause(id: string): void;
  pauseAll(): void;
  cancel(id: string): void;
  cancelRemote(id: string): void;
  refresh(): void;
  seal(): void;
  newBatch(): void;
  restore(): void;
  forget(): void;
  reviewPrevious(): void;
}

/** Owners and admins: the window's forms, drawn by the server page (its action and confirm box). */
export interface WindowControl {
  open: ReactNode;
  close: ReactNode;
}

/** This event so far (owners and admins only); null lines when the counts could not be loaded. */
export interface EventSoFar {
  lines: EventSoFarLine[] | null;
  asOf: string;
  libraryHref: string | null;
}

const PAGE = 50;

function Ico({ name }: { name: "lock" | "unlock" | "warn" | "tick" | "refresh" | "plus" | "minus" | "upload" }) {
  const paths = {
    lock: "M6 9V6.5a4 4 0 0 1 8 0V9M4.5 9h11v8h-11z",
    unlock: "M6 9V6.5a4 4 0 0 1 7.6-1.7M4.5 9h11v8h-11z",
    warn: "M10 3 2.5 16.5h15zM10 8.5v3.5M10 14.2v.1",
    tick: "m5 10 3.5 3.5L15 7",
    refresh: "M15.5 7.5A6 6 0 1 0 16 12M15.5 3.5v4h-4",
    plus: "M10 4.5v11M4.5 10h11",
    minus: "M4.5 10h11",
    upload: "M10 13V3.5M6 7.5l4-4 4 4M3.5 13v3.5h13V13",
  } as const;
  return (
    <svg className="hm-up-ico" viewBox="0 0 20 20" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}

function Bar({ value, max, label, small }: { value: number; max: number; label: string; small?: boolean }) {
  const pct = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  return (
    <span className={small ? "hm-up-bar hm-up-bar--sm" : "hm-up-bar"} role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max || 1} aria-valuenow={Math.min(value, max)}>
      <span style={{ width: `${(pct * 100).toFixed(1)}%` }} />
    </span>
  );
}

function Steps({ step }: { step: number }) {
  return (
    <ol className="hm-up-steps" aria-label="Uploading a batch">
      {STEPS.map((s, i) => {
        const n = i + 1;
        const done = n < step;
        const now = n === step;
        return (
          <li key={s.title} className={done ? "is-done" : now ? "is-now" : undefined} aria-current={now ? "step" : undefined}>
            <span className="hm-up-mark" aria-hidden="true">{done ? <Ico name="tick" /> : n}</span>
            <strong>
              {s.title}
              <span className="visually-hidden">{done ? " (done)" : now ? " (now)" : ""}</span>
            </strong>
            <span>{s.note}</span>
          </li>
        );
      })}
    </ol>
  );
}

function Alert({ children }: { children: ReactNode }) {
  return (
    <div className="hm-up-alert" role="alert">
      <Ico name="warn" />
      <p>{children}</p>
    </div>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return <p className="hm-up-notice">{children}</p>;
}

/** The P6-025 upload page body: the window bar, this batch, the side column and the photos. */
export function UploadView({
  model: m,
  actions: a,
  windowControl,
  eventSoFar,
}: {
  model: UploadModel;
  actions: UploadActions;
  windowControl: WindowControl | null;
  eventSoFar: EventSoFar | null;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [page, setPage] = useState(0);
  const [remotePage, setRemotePage] = useState(0);
  const [confirming, setConfirming] = useState<UploadRow | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const filesRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = dialog.current;
    if (confirming && box && typeof box.showModal === "function" && !box.open) box.showModal();
  }, [confirming]);

  const canControl = windowControl !== null;
  const bar = windowBar(m.open, canControl);
  // One lime button a screen: while the window is shut, an owner's lime is Open upload window.
  const limeFree = m.open || !canControl;
  const lime = (wanted: boolean) => (wanted && limeFree ? "hm-btn hm-btn--primary" : "hm-btn hm-btn--secondary");

  const step = m.loaded ? batchStep({ rows: m.rows.length, batch: m.batch, canSeal: m.canSeal }) : 1;
  const sealed = step === 4;
  const totals = sendTotals(m.rows);
  const counts = filterCounts(m.rows);
  const listed = filterRows(m.rows, filter);
  const pages = Math.max(1, Math.ceil(listed.length / PAGE));
  const current = Math.min(page, pages - 1);
  const shown = listed.slice(current * PAGE, (current + 1) * PAGE);
  const selectingDisabled = !m.loaded || !m.ready || m.busy || m.running || m.selecting || m.cancelling.size > 0;
  const full = m.capacityUsed >= MAX_FILES;
  const canStart = m.ready && !m.busy && !m.running && !m.selecting && m.open && m.rows.length > 0 && (m.batch === null || m.batch.status === "uploading");
  // Start shows while a photo is left to send from this browser; after a reload, once its file is chosen again.
  const unfinished = m.rows.some((r) => ["queued", "creating", "uploading", "paused", "retryable"].includes(r.state) && !r.plan.cancelRequested && !!r.file);
  const needsFile = !m.running && m.rows.some((r) => !r.file && ["paused", "retryable"].includes(r.state) && !r.plan.cancelRequested);
  const failure = failureOf(m.message);
  const notice = noticeFor(m.message);
  const chosenNow = !m.selecting && m.selection !== null && SELECTION_MESSAGE.test(m.message) ? selectionLines(m.selection, m.selectionIssues) : null;
  const remotePages = Math.max(1, Math.ceil(m.remote.length / PAGE));
  const currentRemote = Math.min(remotePage, remotePages - 1);
  const remoteOpen = m.remote.filter((s) => ["initiated", "uploading"].includes(s.status)).length;
  const reasons = sealed ? reasonGroups(m.rows, m.remote) : [];

  function choose(files: FileList | File[] | null) {
    if (!files || selectingDisabled) return;
    a.select(Array.from(files));
  }
  function showFilter(next: Filter) {
    setFilter(next);
    setPage(0);
  }

  const picker = (label: string, primary = false) => (
    <label className={`${primary ? lime(true) : "hm-btn hm-btn--secondary"} hm-up-pick${selectingDisabled ? " is-disabled" : ""}`}>
      <input
        id="photo-files"
        className="visually-hidden"
        type="file"
        accept="image/jpeg,image/mpo,.jpg,.jpeg,.mpo"
        multiple
        disabled={selectingDisabled}
        onChange={(e) => {
          choose(e.target.files);
          e.target.value = "";
        }}
      />
      {label}
    </label>
  );
  const drop = (big: boolean) => (
    <div
      className={big ? "hm-up-drop hm-up-drop--big" : "hm-up-drop"}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        choose(e.dataTransfer.files);
      }}
    >
      {big ? <Ico name="upload" /> : null}
      <div className="hm-up-drop__copy">
        <strong>{big ? "Drop photos here, or choose them" : "Add more photos to this batch"}</strong>
        <span>JPEG or MPO originals, up to 50 MB and 40 megapixels each.</span>
      </div>
      {picker("Choose photos", big)}
      <label htmlFor="photo-files" className="visually-hidden">JPEG or MPO original files</label>
      <p className="hm-up-drop__cap">{count(m.capacityUsed)} of {count(MAX_FILES)} places used in this batch</p>
    </div>
  );

  return (
    <div className="hm-up-body">
      <div className={m.open ? "hm-up-win" : "hm-up-win hm-up-win--shut"}>
        <p className="hm-up-win__state">
          <Ico name={m.open ? "unlock" : "lock"} />
          <strong>{bar.title}</strong>
          <span>{bar.text}</span>
        </p>
        {windowControl ? (m.open ? windowControl.close : windowControl.open) : null}
      </div>

      <div role="status" aria-live="polite" aria-atomic="true" className="hm-up-live">
        {!m.loaded && !m.initError ? <Notice>Getting the upload ready…</Notice> : null}
        {m.selecting ? <Notice>Checking {m.chosen > 0 ? `${count(m.chosen)} ${plural(m.chosen, "photo", "photos")}` : "the chosen photos"} before they upload. Large selections take a little while.</Notice> : null}
        {notice ? <Notice>{notice}</Notice> : null}
        {chosenNow ? <Notice>{chosenNow.ok}</Notice> : null}
      </div>
      {m.initError ? <Alert>{m.initError}</Alert> : null}
      {failure ? (
        <Alert>
          {failure.code === "capacity" && m.chosen > MAX_FILES ? (
            tooManyChosen(m.chosen)
          ) : (
            <>
              <strong>{failure.title}.</strong> {failure.todo} <span className="hm-up-code">{failure.code}</span>
            </>
          )}
        </Alert>
      ) : null}
      {chosenNow?.problem ? <Alert>{chosenNow.problem}</Alert> : null}

      <div className="hm-up-grid">
        <div className="hm-up-main">
          <section className="hm-up-sec" aria-labelledby="upload-heading">
            <div className="hm-up-sec__head">
              <h2 id="upload-heading">This batch</h2>
              {m.batch ? <p>{sealed ? "Finished on this browser" : "Started on this browser"}</p> : null}
            </div>
            <Steps step={step} />

            {m.loaded && !m.ready && !m.initError ? (
              <div className="hm-up-note">
                <h3>Your saved batch couldn’t be checked</h3>
                <p>This browser has a note of a batch, but it couldn’t be checked with the server. Try again, or forget it here.</p>
                <div className="hm-up-note__acts">
                  <button type="button" className="hm-btn hm-btn--secondary" disabled={m.busy} onClick={() => a.restore()}>Try again</button>
                  <button type="button" className="hm-up-plain" disabled={m.busy} onClick={() => a.forget()}>Forget this batch here</button>
                </div>
                <p className="hm-up-hint">Forgetting only clears this browser’s note; uploads already on the server stay.</p>
              </div>
            ) : null}

            {needsFile && !sealed ? (
              <div className="hm-up-note">
                <h3>Your last batch is saved on this browser</h3>
                <p>Choose the same photos again to carry on. Parts already sent are reused, and photos already uploaded are skipped.</p>
              </div>
            ) : null}

            {step === 1 ? drop(true) : null}
            {step === 1 ? (
              <details className="hm-up-why hm-up-needsfold">
                <summary id="hm-up-needs-heading">
                  <Ico name="plus" />
                  <Ico name="minus" />
                  What a photo needs
                </summary>
                <ul className="hm-up-rules">
                  {PHOTO_NEEDS.map((rule) => <li key={rule}>{rule}</li>)}
                </ul>
              </details>
            ) : null}

            {step === 2 || step === 3 ? (
              <div className="hm-up-send">
                <p className="hm-up-send__n">
                  <span className="hm-up-big">{count(totals.uploaded)}</span>
                  <span>of {count(totals.total)} {plural(totals.total, "photo", "photos")} uploaded</span>
                </p>
                <Bar value={totals.uploaded} max={totals.total} label="Photos uploaded in this batch" />
                <p className="hm-up-sub">{sizeLabel(totals.sent)} of {sizeLabel(totals.size)} sent. Uploading is only sending; each photo is checked after it arrives.</p>
                <div className="hm-up-acts">
                  {m.running ? (
                    <button type="button" className="hm-up-plain" onClick={() => a.pauseAll()}>Pause all</button>
                  ) : unfinished ? (
                    <button type="button" className={lime(true)} disabled={!canStart} onClick={() => a.start()}>Start uploading</button>
                  ) : null}
                  {counts.fix > 0 ? (
                    <a
                      className="hm-up-needs"
                      href="#hm-up-files"
                      onClick={() => {
                        showFilter("fix");
                        filesRef.current?.focus();
                      }}
                    >
                      <Ico name="warn" />
                      {count(counts.fix)} {plural(counts.fix, "photo", "photos")} to fix
                    </a>
                  ) : null}
                </div>
              </div>
            ) : null}

            {sealed && m.batch ? (
              <div className="hm-up-check">
                <h3>
                  {(() => {
                    const arrivedN = m.batch.sessions.filter((s) => s.status === "completed").length;
                    const all = m.batch.sessions.length;
                    return arrivedN === all ? `Batch finished: all ${count(all)} ${plural(all, "photo", "photos")} arrived` : `Batch finished: ${count(arrivedN)} of ${count(all)} ${plural(all, "photo", "photos")} arrived`;
                  })()}
                </h3>
                <p>{m.batch.validationPendingCount > 0 ? "Some are still being checked; Refresh results to see how they did." : "These are the results now."}</p>
              </div>
            ) : null}

            {m.batch ? (
              <div className="hm-up-res">
                <div className="hm-up-res__head">
                  <h3>What happened to the photos that arrived</h3>
                  <button type="button" className="hm-up-plain" disabled={m.busy || m.running || m.selecting || !m.ready} onClick={() => a.refresh()}>
                    <Ico name="refresh" />
                    Refresh results
                  </button>
                </div>
                <ul className="hm-up-ledger" aria-label="What happened to the photos that arrived">
                  {batchLedger(m.batch, { sealed, reasonsBelow: reasons.length > 0 }).map((line) => (
                    <li key={line.key} className={line.tone === "plain" ? undefined : `is-${line.tone}`}>
                      <span className="hm-up-ledger__n">{count(line.n)}</span>
                      <span className="hm-up-ledger__what">{line.what}</span>
                      <span className="hm-up-ledger__then">{line.then}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {reasons.length ? (
              <table className="hm-up-probs">
                <caption className="visually-hidden">Photos that weren’t accepted, grouped by reason</caption>
                <thead>
                  <tr><th scope="col">Why</th><th scope="col">Photos</th><th scope="col">What to do</th></tr>
                </thead>
                <tbody>
                  {reasons.map((group) => (
                    <tr key={group.why}>
                      <td>{group.why}</td>
                      <td>
                        {[...group.names.slice(0, 20), ...(group.names.length > 20 ? [`${count(group.names.length - 20)} more`] : []), ...(group.unnamed ? [`${count(group.unnamed)} from another tab or device`] : [])].join(", ")}
                      </td>
                      <td>{group.todo}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : null}

            {step === 3 ? (
              <div className="hm-up-decide">
                <button type="button" className={lime(true)} disabled={m.busy || !m.canSeal} onClick={() => a.seal()}>Finish this batch</button>
                <p>Finishing closes the batch to new photos. Photos still being checked carry on, and you can start the next batch straight away.</p>
              </div>
            ) : null}

            {m.canNewBatch ? (
              <div className="hm-up-decide">
                <button type="button" className={lime(true)} disabled={m.busy} onClick={() => { a.newBatch(); setPage(0); setFilter("all"); }}>Start a new batch</button>
                <p>{sealed ? "This batch is closed to new photos. Starting a new batch moves this one to Earlier batches." : "Every photo here was cancelled before it started. Start a new batch to choose again."}</p>
              </div>
            ) : null}

            {(step === 2 || step === 3) && !full ? drop(false) : null}
            {!sealed && m.batch?.status === "uploading" && full ? (
              <Alert>This batch holds {count(MAX_FILES)} photos, cancelled ones included. Finish it, then start a new batch for the rest.</Alert>
            ) : null}

            {m.remote.length > 0 ? (
              <div className="hm-up-other">
                <p>
                  <strong>
                    {count(m.remote.length)} {plural(m.remote.length, "upload", "uploads")} started in another tab or on another device
                  </strong>
                </p>
                <p>They take places in this batch. Finish them there{remoteOpen ? ", or cancel the ones that haven’t finished" : ""}.</p>
                {remoteOpen ? (
                  <details className="hm-up-why">
                    <summary>
                      <Ico name="plus" />
                      <Ico name="minus" />
                      Cancel the ones that haven’t finished
                    </summary>
                    <ul className="hm-up-others">
                      {m.remote.slice(currentRemote * PAGE, (currentRemote + 1) * PAGE).map((s, i) => {
                        const n = currentRemote * PAGE + i + 1;
                        const state = sessionState(s);
                        const unfinishedRemote = ["initiated", "uploading"].includes(s.status);
                        return (
                          <li key={s.id}>
                            <span>Upload {count(n)}: {unfinishedRemote ? "not finished" : state === "aborted" ? "cancelled" : state === "expired" ? "ran out of time" : "arrived"}</span>
                            {unfinishedRemote ? (
                              <button type="button" className="hm-up-plain hm-up-plain--row" disabled={m.busy || m.running || m.cancelling.has(s.id)} onClick={() => a.cancelRemote(s.id)}>
                                {m.cancelling.has(s.id) ? "Cancelling…" : "Cancel"}
                                <span className="visually-hidden"> upload {n}</span>
                              </button>
                            ) : null}
                          </li>
                        );
                      })}
                    </ul>
                    {remotePages > 1 ? (
                      <nav className="hm-up-pager" aria-label="Uploads from another tab, pages">
                        <span>Page {currentRemote + 1} of {remotePages}</span>
                        <span className="hm-up-pager__btns">
                          <button type="button" className="hm-up-plain" disabled={!currentRemote} onClick={() => setRemotePage(currentRemote - 1)}>Previous {PAGE}</button>
                          <button type="button" className="hm-up-plain" disabled={currentRemote + 1 >= remotePages} onClick={() => setRemotePage(currentRemote + 1)}>Next {PAGE}</button>
                        </span>
                      </nav>
                    ) : null}
                  </details>
                ) : null}
              </div>
            ) : null}
          </section>
        </div>

        <div className="hm-up-side">
          {eventSoFar ? (
            <section className="hm-up-box" aria-labelledby="hm-up-event-heading">
              <h2 id="hm-up-event-heading">This event so far</h2>
              <p>Every batch, from every photographer. As of {eventSoFar.asOf}; {m.batch ? "Refresh results updates it too." : "reload the page to update it."}</p>
              {eventSoFar.lines ? (
                <ul className="hm-up-ledger hm-up-ledger--mini">
                  {eventSoFar.lines.map((line) => (
                    <li key={line.what} className={line.warn ? "is-warn" : undefined}>
                      <span className="hm-up-ledger__n">{count(line.n)}</span>
                      <span className="hm-up-ledger__what">{line.what}</span>
                      {line.warn && eventSoFar.libraryHref ? (
                        <span className="hm-up-ledger__then"><a className="hm-up-link" href={eventSoFar.libraryHref}>See them in the photo library</a></span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="hm-up-quiet"><strong>Not loaded.</strong> {m.batch ? "Refresh results to try again." : "Reload the page to try again."}</p>
              )}
            </section>
          ) : null}
        </div>
      </div>

      {m.rows.length ? (
        <section className="hm-up-sec hm-up-files" aria-labelledby="hm-up-files-heading" id="hm-up-files">
          <div className="hm-up-sec__head">
            <h2 id="hm-up-files-heading">Photos in this batch</h2>
          </div>
          <div className="hm-up-chips" role="group" aria-label="Show photos">
            {FILTERS.map((f) => (
              <button key={f.key} type="button" className="hm-up-chip" aria-pressed={filter === f.key} onClick={() => showFilter(f.key)}>
                {f.label} ({count(counts[f.key])})
              </button>
            ))}
          </div>
          <div className="hm-up-pager">
            <span>{pageLine(current, PAGE, listed.length)}</span>
            {pages > 1 ? (
              <span className="hm-up-pager__btns">
                <button type="button" className="hm-up-plain" disabled={current === 0} onClick={() => setPage(current - 1)}>Previous {PAGE}</button>
                <button type="button" className="hm-up-plain" disabled={current + 1 >= pages} onClick={() => setPage(current + 1)}>Next {PAGE}</button>
              </span>
            ) : null}
          </div>
          <div className="hm-up-fcol">
            <div className="hm-up-fhead" aria-hidden="true">
              <table className="hm-up-tbl">
                <thead>
                  <tr><th>Photo</th><th>Size</th><th>Status</th><th /></tr>
                </thead>
              </table>
            </div>
            <div className="hm-up-flist" role="region" aria-label="Photos on this page; scroll to see them all" tabIndex={0} ref={filesRef}>
              <table className="hm-up-tbl">
                <caption className="visually-hidden">Photos in this batch</caption>
                <thead className="hm-up-srhead">
                  <tr>
                    <th scope="col">Photo</th>
                    <th scope="col">Size</th>
                    <th scope="col">Status</th>
                    <th scope="col"><span className="visually-hidden">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map(({ row, view }) => (
                    <PhotoRow key={row.plan.id} row={row} view={view} model={m} actions={a} onCancel={() => setConfirming(row)} />
                  ))}
                  {shown.length === 0 ? (
                    <tr><td colSpan={4} className="hm-up-quiet">{filter === "fix" ? "Nothing to fix." : "No photos here."}</td></tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      ) : null}

      <dialog ref={dialog} className="hm-confirm" aria-labelledby="hm-up-cancel-title" aria-describedby="hm-up-cancel-body" onClose={() => setConfirming(null)}>
        <h2 id="hm-up-cancel-title">Cancel {confirming?.plan.name ?? "this photo"}?</h2>
        <p id="hm-up-cancel-body">Its upload stops and the part already sent is thrown away.</p>
        <ul className="hm-confirm__points">
          <li>It still takes one of the batch’s {count(MAX_FILES)} places.</li>
        </ul>
        <div className="hm-confirm__acts">
          <button type="button" className="hm-confirm__cancel" onClick={() => dialog.current?.close()}>Cancel</button>
          <button
            type="button"
            className="hm-up-plain hm-up-plain--danger"
            onClick={() => {
              if (confirming) a.cancel(confirming.plan.id);
              dialog.current?.close();
            }}
          >
            Cancel upload
          </button>
        </div>
      </dialog>
          <section className="hm-up-box hm-up-box--quiet hm-up-earlier" aria-labelledby="previous-batches-heading">
        <div className="hm-up-box__head">
          <h2 id="previous-batches-heading">Earlier batches</h2>
          <button type="button" className="hm-up-plain" disabled={!m.loaded || m.busy || m.reviewingPrevious} onClick={() => a.reviewPrevious()}>
            <Ico name="refresh" />
            {m.reviewingPrevious ? "Checking…" : "Refresh"}
          </button>
        </div>
        <p>A batch moves here when you start the next one. This browser keeps the last 5 for 7 days, and their photos keep being checked.</p>
        {m.previousBatches.length ? (
          <ul className="hm-up-pbs" aria-label="Earlier batches">
            {m.previousBatches.map((batch) => (
              <EarlierBatchEntry key={batch.id} batch={batch} movedAt={m.previousTimes[batch.id] ?? null} />
            ))}
          </ul>
        ) : (
          <p className="hm-up-quiet">{m.reviewingPrevious ? "Checking them with the server…" : "Select Refresh to see how they did."}</p>
        )}
      </section>
    </div>
  );
}

function PhotoRow({ row, view, model: m, actions: a, onCancel }: { row: UploadRow; view: ReturnType<typeof rowView>; model: UploadModel; actions: UploadActions; onCancel: () => void }) {
  const busy = m.busy || m.selecting;
  const unfinished = ["queued", "creating", "uploading", "paused", "retryable"].includes(row.state);
  const cancelling = m.cancelling.has(row.plan.id);
  const name = <span className="visually-hidden"> {row.plan.name}</span>;
  const actions: ReactNode[] = [];
  if (unfinished && !row.plan.cancelRequested) {
    if (row.state === "uploading" || row.state === "creating") {
      actions.push(<button key="pause" type="button" className="hm-up-plain hm-up-plain--row" disabled={busy} onClick={() => a.pause(row.plan.id)}>Pause{name}</button>);
    }
    if ((row.state === "paused" || row.state === "retryable") && !m.running) {
      actions.push(<button key="go" type="button" className="hm-up-plain hm-up-plain--row" disabled={busy || !row.file || !m.open} onClick={() => a.start([row.plan.id])}>{row.state === "retryable" ? "Retry" : "Resume"}{name}</button>);
    }
    if (row.state !== "uploading" && row.state !== "creating") {
      actions.push(<button key="cancel" type="button" className="hm-up-plain hm-up-plain--row" disabled={busy || cancelling} onClick={onCancel}>{cancelling ? "Cancelling…" : "Cancel"}{name}</button>);
    }
  } else if (unfinished && row.plan.cancelRequested) {
    actions.push(<button key="cancel" type="button" className="hm-up-plain hm-up-plain--row" disabled={busy || cancelling} onClick={() => a.cancel(row.plan.id)}>{cancelling ? "Cancelling…" : "Retry the cancel"}{name}</button>);
  }
  const bad = view.tone === "bad";
  return (
    <tr className={bad ? "is-bad" : undefined}>
      <td className="hm-up-fname">{row.plan.name}</td>
      <td className="hm-up-fsize">{sizeLabel(row.plan.size)}</td>
      <td>
        <div className="hm-up-fcell">
          <span className={`hm-up-fst hm-up-fst--${view.tone}`}>
            {bad ? <Ico name="warn" /> : view.tone === "ok" ? <Ico name="tick" /> : null}
            {view.status}
          </span>
          {view.percent !== null ? <Bar small value={view.percent} max={100} label={`${row.plan.name} sent`} /> : null}
          {view.line ? <span className="hm-up-fwhy">{view.line}</span> : null}
        </div>
      </td>
      <td><div className="hm-up-rowacts">{actions}</div></td>
    </tr>
  );
}

export function EarlierBatchEntry({ batch, movedAt }: { batch: UploadBatch; movedAt: number | null }) {
  const e = earlierBatch(batch);
  let when: string | null = null;
  if (movedAt !== null) {
    try {
      when = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" }).format(new Date(movedAt));
    } catch {
      when = null;
    }
  }
  const rest = [
    `${count(e.duplicate)} already here`,
    e.rejected ? <span key="r" className="hm-up-bad">{count(e.rejected)} rejected</span> : "0 rejected",
    `${count(e.failed)} check didn’t finish`,
    ...(e.checking ? [`${count(e.checking)} being checked`] : []),
  ];
  return (
    <li>
      {when ? <p className="hm-up-pb__when">Moved here {when}</p> : null}
      <p className="hm-up-pb__n"><strong>{count(e.accepted)}</strong> of {count(e.arrived)} accepted</p>
      <p className="hm-up-pb__rest">
        {rest.map((part, i) => (
          <span key={i}>{i ? ", " : ""}{part}</span>
        ))}
      </p>
      {e.notAccepted > 0 && e.reasons ? (
        <details className="hm-up-why">
          <summary>
            <Ico name="plus" />
            <Ico name="minus" />
            Why {count(e.notAccepted)} {plural(e.notAccepted, "wasn’t", "weren’t")} accepted
          </summary>
          <p>{e.reasons}</p>
        </details>
      ) : null}
    </li>
  );
}

