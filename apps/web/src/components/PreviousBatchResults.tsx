"use client";

import { useState } from "react";
import { sessionState, stateLabel } from "../lib/upload-engine.ts";
import { validationMessage, type UploadBatch } from "../lib/upload-contract.ts";

/** Receives only freshly authorized responses; no local result cache is rendered. */
export default function PreviousBatchResults({ batch }: { batch: UploadBatch }) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(batch.sessions.length / 50));
  const currentPage = Math.min(page, pages - 1);
  return <article className="card" aria-label={`Previous batch ${batch.id}`}>
    <h3>Batch <code>{batch.id}</code></h3>
    <p>Status: {batch.status}. Background validation and processing may still be pending.</p>
    <p>{batch.originalCount} accepted · {batch.validationPendingCount} awaiting validation · {batch.duplicateCount} duplicate · {batch.rejectedCount} rejected · {batch.validationFailedCount} validation failed</p>
    <ol start={currentPage * 50 + 1} aria-label="Previous batch validation results">
      {batch.sessions.slice(currentPage * 50, (currentPage + 1) * 50).map(session => <li key={session.id}>
        <p><code>{session.id}</code> · {stateLabel[sessionState(session)]}</p>
        {session.validationErrorCode && <p>{validationMessage(session.validationErrorCode)} ({session.validationErrorCode})</p>}
      </li>)}
    </ol>
    {batch.sessions.length === 0 && <p>No upload sessions were created in this batch.</p>}
    <nav className="upload-toolbar" aria-label={`Batch ${batch.id} result pages`}>
      <button className="secondary" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>Previous results</button>
      <span>Page {currentPage + 1} of {pages}</span>
      <button className="secondary" disabled={currentPage + 1 >= pages} onClick={() => setPage(currentPage + 1)}>Next results</button>
    </nav>
  </article>;
}
