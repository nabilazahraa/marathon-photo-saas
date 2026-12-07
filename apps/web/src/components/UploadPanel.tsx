"use client";

import { useEffect, useState } from "react";
import { UploadEngine, stateLabel, sessionState, type UploadRow } from "../lib/upload-engine.ts";
import { uploadMessage, validationMessage } from "../lib/upload-contract.ts";
import { UploadPlanStore } from "../lib/upload-storage.ts";
import { browserUploadApi, putPart } from "../lib/upload-transport.ts";
import PreviousBatchResults from "./PreviousBatchResults.tsx";

const sizeLabel = (size: number) => `${(size / 1024 / 1024).toFixed(2)} MiB`;
const pageSize = 50;

function FileRow({ row, engine, busy }: { row: UploadRow; engine: UploadEngine; busy: boolean }) {
  const percent = Math.min(100, Math.floor(row.loaded / row.plan.size * 100));
  const unfinished = ["queued", "creating", "uploading", "paused", "retryable"].includes(row.state);
  return <li className="upload-row">
    <div className="upload-file-copy"><strong>{row.plan.name}</strong><span className="muted">{sizeLabel(row.plan.size)}</span><span>{stateLabel[row.state]}</span>
      {row.session?.validationErrorCode && <span>{validationMessage(row.session.validationErrorCode)} <small>({row.session.validationErrorCode})</small></span>}
      {row.error && <span className="upload-error">{uploadMessage(row.error)}</span>}
      {row.plan.expiresAt && unfinished && <small className="muted">Session expires {new Date(row.plan.expiresAt).toLocaleString()}</small>}
    </div>
    <div className="upload-file-progress">
      <progress max={row.plan.size} value={row.loaded} aria-label={`${row.plan.name} transfer`} />
      <span>{sizeLabel(row.loaded)} / {sizeLabel(row.plan.size)} · {percent}%</span>
    </div>
    <div className="upload-row-actions">
      {unfinished && !row.plan.cancelRequested && <button className="secondary" disabled={busy} onClick={() => engine.pause(row.plan.id)}>Pause</button>}
      {unfinished && !row.plan.cancelRequested && !engine.running && <button disabled={busy || !row.file || !engine.windowOpen} onClick={() => void engine.start([row.plan.id])}>{row.state === "retryable" ? "Retry" : "Resume"}</button>}
      {unfinished && <button className="secondary" disabled={busy || engine.cancelling.has(row.plan.id)} onClick={() => void engine.cancel(row.plan.id)}>{engine.cancelling.has(row.plan.id) ? "Cancelling…" : row.plan.cancelRequested ? "Retry cancellation" : "Cancel upload"}</button>}
    </div>
  </li>;
}

export default function UploadPanel({ ownerScope, orgId, eventId, eventName, initialWindowOpen }: { ownerScope: string; orgId: string; eventId: string; eventName: string; initialWindowOpen: boolean }) {
  const [engine, setEngine] = useState<UploadEngine | null>(null);
  const [, redraw] = useState(0);
  const [page, setPage] = useState(0);
  const [remotePage, setRemotePage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [initError, setInitError] = useState("");
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let current: UploadEngine | undefined;
    try {
      current = new UploadEngine({ api: browserUploadApi(`/dashboard/o/${orgId}/events/${eventId}/upload/control`), put: putPart, store: new UploadPlanStore(window.localStorage, ownerScope, orgId, eventId), windowOpen: initialWindowOpen });
      current.onChange = () => { timer ??= setTimeout(() => { timer = undefined; redraw(n => n + 1); }, 150); };
      setEngine(current); void current.restore();
    } catch { setInitError("Browser recovery storage is unavailable. Allow storage for this site, then reload."); }
    return () => { current?.dispose(); clearTimeout(timer); };
  }, [ownerScope, orgId, eventId, initialWindowOpen]);
  async function action(run: () => Promise<void>) { if (busy) return; setBusy(true); try { await run(); } finally { setBusy(false); } }
  const rows = engine ? [...engine.rows.values()] : [];
  const total = rows.reduce((n, r) => n + r.plan.size, 0);
  const transferred = rows.reduce((n, r) => n + r.loaded, 0);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pageCount - 1);
  const remote = engine?.batch?.sessions.filter(s => !engine.rows.has(s.id)) ?? [];
  const remotePageCount = Math.max(1, Math.ceil(remote.length / pageSize));
  const currentRemotePage = Math.min(remotePage, remotePageCount - 1);
  const selectingDisabled = !engine?.ready || busy || engine.running || engine.selecting || !!engine.cancelling.size;
  const open = engine?.windowOpen ?? initialWindowOpen;
  return <section aria-labelledby="upload-heading">
    <div className="card upload-intro">
      <div><p className="eyebrow">PHOTOGRAPHER WORKSPACE</p><h2 id="upload-heading">Upload originals</h2><p className="muted">{eventName} · JPEG or MPO originals · up to 50 MiB each · 2,000 files per batch</p></div>
      <span className={`badge ${open ? "ok" : "warn"}`}>Upload window {open ? "open" : "closed"}</span>
    </div>
    {!open && <p className="flash error">The organizer has closed this event’s upload window. New sessions, part signing and completion are unavailable. You can refresh results or cancel an existing upload. The event may remain published.</p>}
    {initError && <p className="flash error" role="alert">{initError}</p>}
    <p role="status" aria-live="polite" aria-atomic="true" className="upload-notice">{engine?.message || "Preparing secure upload recovery…"}</p>
    {engine && !engine.ready && <div className="upload-toolbar"><button disabled={busy} onClick={() => void action(() => engine.restore())}>Retry saved-batch verification</button><button className="secondary" disabled={busy} onClick={() => engine.forgetSavedPlan()}>Forget local recovery metadata</button></div>}
    <div className="card upload-drop" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); if (!selectingDisabled && engine) void engine.select(Array.from(e.dataTransfer.files)); }}>
      <h3>Choose your photographs</h3><p className="muted">Select or drop multiple JPEG or MPO photos. To resume after reloading, reselect the exact originals. Files are checked in slices; your originals stay on this device until transfer starts.</p>
      <label htmlFor="photo-files">JPEG or MPO original files</label>
      <input id="photo-files" type="file" accept="image/jpeg,image/mpo,.jpg,.jpeg,.mpo" multiple disabled={selectingDisabled} onChange={e => { if (engine && e.target.files) void engine.select(Array.from(e.target.files)); e.target.value = ""; }} />
      {engine?.selecting && <p>Checking file identities. Large selections may take time.</p>}
    </div>
    {engine && <>
      <div className="card upload-summary">
        <div className="upload-summary-stats"><strong>{engine.capacityUsed} / 2,000 session slots</strong><span>{sizeLabel(transferred)} / {sizeLabel(total)} transferred</span><span>Batch: {engine.batch?.status ?? "not started"}</span></div>
        {engine.batch && <p>Current batch <code>{engine.batch.id}</code></p>}
        <progress max={total || 1} value={transferred} aria-label="Overall original transfer" />
        <p className="muted">Transfer progress measures bytes sent to storage. Acceptance is reported separately by validation.</p>
        <div className="upload-toolbar">
          <button disabled={!engine.ready || busy || engine.running || engine.selecting || !open || !rows.length || (engine.batch !== null && engine.batch.status !== "uploading")} onClick={() => void engine.start()}>Start / resume uploads</button>
          <button className="secondary" disabled={!engine.running} onClick={() => engine.pauseAll()}>Pause all</button>
          <button className="secondary" disabled={busy || engine.running || engine.selecting || !engine.ready} onClick={() => void action(() => engine.refresh())}>Refresh window and results</button>
          <button className="secondary" disabled={busy || !engine.canSeal} onClick={() => void action(() => engine.seal())}>Seal batch</button>
          {engine.canNewBatch && <button className="secondary" disabled={busy} onClick={() => { engine.newBatch(); setPage(0); }}>New batch</button>}
        </div>
        {engine.batch && <p className="upload-results">{engine.batch.originalCount} accepted · {engine.batch.validationPendingCount} awaiting validation · {engine.batch.duplicateCount} duplicate · {engine.batch.rejectedCount} rejected · {engine.batch.validationFailedCount} validation failed</p>}
        {engine.batch && engine.batch.status !== "uploading" && <p>Batch sealed{engine.batch.status === "completed" ? " and reconciled" : engine.batch.status === "failed" ? " with failures" : "; background processing may still be running"}. Accepted originals remain accepted.</p>}
      </div>
      {rows.length ? <><ol className="upload-list" aria-label="Selected photographs" start={currentPage * pageSize + 1}>{rows.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map(row => <FileRow key={row.plan.id} row={row} engine={engine} busy={busy || engine.selecting} />)}</ol><nav className="upload-toolbar" aria-label="Photograph pages"><button className="secondary" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous files</button><span>Page {currentPage + 1} of {pageCount} · {rows.length} files</span><button className="secondary" disabled={currentPage + 1 >= pageCount} onClick={() => setPage(currentPage + 1)}>Next files</button></nav></> : <div className="empty-state"><h3>No originals selected</h3><p>Choose JPEG files above to prepare a batch. Uploading begins when you select Start.</p></div>}
      {engine.selectionIssues.length > 0 && <div className="card"><h3>Files needing attention</h3><ul>{engine.selectionIssues.slice(0, 50).map((issue, i) => <li key={i}><strong>{issue.name}</strong> ({sizeLabel(issue.size)}) — {issue.reason}</li>)}</ul>{engine.selectionIssues.length > 50 && <p>{engine.selectionIssues.length - 50} more invalid selections. Correct the files and select them again.</p>}</div>}
      {remote.length > 0 && <details className="card"><summary>{remote.length} sessions without local file fingerprints</summary><p>These sessions may come from another tab. They consume batch capacity. The browser will not guess which originals belong to them. Unfinished sessions can be explicitly cancelled.</p><ul>{remote.slice(currentRemotePage * pageSize, (currentRemotePage + 1) * pageSize).map(s => <li key={s.id}><span>Session {s.id} · {stateLabel[sessionState(s)]}</span>{s.validationErrorCode && <p>{validationMessage(s.validationErrorCode)} ({s.validationErrorCode})</p>}{["initiated", "uploading"].includes(s.status) && <button className="secondary" disabled={busy || engine.running || engine.cancelling.has(s.id)} onClick={() => void engine.cancelRemote(s.id)}>Cancel this session</button>}</li>)}</ul><nav className="upload-toolbar" aria-label="Recovered session pages"><button className="secondary" disabled={!currentRemotePage} onClick={() => setRemotePage(currentRemotePage - 1)}>Previous sessions</button><span>{currentRemotePage + 1} / {remotePageCount}</span><button className="secondary" disabled={currentRemotePage + 1 >= remotePageCount} onClick={() => setRemotePage(currentRemotePage + 1)}>Next sessions</button></nav></details>}
      <section className="card" aria-labelledby="previous-batches-heading">
        <h2 id="previous-batches-heading">Previous batch results</h2>
        <p className="muted">This browser remembers the latest five sealed batches for this organization and event for seven days. Only batch references are retained; filenames and photo bytes are not archived. Results below are fetched with live authorization when you refresh. Starting a new batch does not stop validation of earlier batches.</p>
        <button className="secondary" disabled={busy || engine.reviewingPrevious} onClick={() => void engine.reviewPreviousBatches()}>{engine.reviewingPrevious ? "Verifying previous batches…" : "Load / refresh previous batches"}</button>
        {engine.previousBatches.map(batch => <PreviousBatchResults key={batch.id} batch={batch} />)}
      </section>
      <p className="muted upload-help">Pause stops the browser transfer and keeps the server session. Cancel explicitly aborts it. Sessions last 24 hours from creation. Refresh results when needed; this page does not poll automatically. Recovery metadata stays in this browser; no photos or signed storage URLs are saved.</p>
    </>}
  </section>;
}
