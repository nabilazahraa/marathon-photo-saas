/**
 * P6-025: synthetic upload page states for the view tests and the screenshot harness. File
 * names, sizes and counts are made up; there are no real photos, people or storage here.
 */
import { MAX_FILES, uploadMessage, type UploadBatch, type UploadSession } from "../../src/lib/upload-contract.ts";
import type { FileState, UploadRow } from "../../src/lib/upload-engine.ts";
import type { EventSoFar, UploadModel } from "../../src/components/UploadView.tsx";

const MB = 1024 * 1024;
const BATCH = "30000000-0000-4000-8000-000000000001";

export function session(id: string, status: UploadSession["status"], validationStatus: UploadSession["validationStatus"] = null, validationErrorCode: UploadSession["validationErrorCode"] = null): UploadSession {
  return { id, uploadBatchId: BATCH, status, expiresAt: "2026-12-18T09:00:00Z", completedAt: null, partSizeBytes: 10 * MB, maxFileSizeBytes: 50 * MB, validationStatus, validationErrorCode };
}

export function row(n: number, state: FileState, extra: Partial<UploadRow> & { code?: UploadSession["validationErrorCode"]; withFile?: boolean; cancelRequested?: boolean } = {}): UploadRow {
  const size = Math.round((10 + (n % 5) + (n % 7) / 10) * MB);
  const id = `40000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
  const arrived = ["awaiting", "accepted", "duplicate", "rejected", "failed"].includes(state);
  const validation = state === "accepted" || state === "duplicate" || state === "rejected" || state === "failed" ? state : state === "awaiting" ? "pending" : null;
  const plan = { id, name: `SAMPLE_${String(n).padStart(4, "0")}.jpg`, size, lastModified: 1000, hashes: [], parts: [], sessionAttempted: state !== "queued", expiresAt: null, cancelRequested: extra.cancelRequested ?? false };
  const result: UploadRow = {
    plan,
    state,
    loaded: arrived ? size : state === "uploading" ? Math.round(size * ((n * 37) % 90 + 5) / 100) : 0,
    ...(extra.withFile === false ? {} : { file: { name: plan.name, size } as unknown as File }),
    ...(state !== "queued" ? { session: session(id, arrived ? "completed" : state === "aborted" ? "aborted" : state === "expired" ? "expired" : "uploading", validation as UploadSession["validationStatus"], extra.code ?? (state === "duplicate" ? "duplicate" : null)) } : {}),
  };
  if (extra.error) result.error = extra.error;
  return result;
}

export function batch(rows: UploadRow[], status: UploadBatch["status"] = "uploading", extra: UploadSession[] = []): UploadBatch {
  const sessions = [...rows.flatMap((r) => (r.session ? [r.session] : [])), ...extra];
  const n = (v: UploadSession["validationStatus"]) => sessions.filter((s) => s.validationStatus === v).length;
  return { id: BATCH, eventId: "aaaaaaaa-0000-4000-8000-000000000001", status, originalCount: n("accepted"), validationPendingCount: n("pending"), duplicateCount: n("duplicate"), rejectedCount: n("rejected"), validationFailedCount: n("failed"), sessions };
}

export function base(over: Partial<UploadModel> = {}): UploadModel {
  return {
    loaded: true, initError: "", ready: true, open: true, rows: [], batch: null, remote: [], running: false, selecting: false, busy: false,
    canSeal: false, canNewBatch: false, capacityUsed: 0, message: "", selection: null, selectionIssues: [], chosen: 0,
    previousBatches: [], previousTimes: {}, reviewingPrevious: false, cancelling: new Set(), ...over,
  };
}

function uploadingRows(): UploadRow[] {
  const rows: UploadRow[] = [];
  let n = 300;
  for (let i = 0; i < 20; i++) rows.push(row(n++, "accepted"));
  rows.push(row(n++, "duplicate"));
  for (let i = 0; i < 6; i++) rows.push(row(n++, "awaiting"));
  rows.push(row(n++, "rejected", { code: "invalid_image" }));
  rows.push(row(n++, "retryable", { error: "storage" }));
  for (let i = 0; i < 3; i++) rows.push(row(n++, "uploading"));
  for (let i = 0; i < 14; i++) rows.push(row(n++, "queued"));
  return rows;
}

export const EVENT_SO_FAR: EventSoFar = {
  lines: [
    { n: 4812, what: "photos accepted", warn: false },
    { n: 3950, what: "in the gallery", warn: false },
    { n: 850, what: "being prepared", warn: false },
    { n: 12, what: "couldn’t be prepared", warn: true },
  ],
  asOf: "10:42",
  libraryHref: "/dashboard/o/x/events/y/photos",
};

function earlier(): UploadBatch[] {
  const one: UploadBatch = { ...batch([], "processing", [
    session("50000000-0000-4000-8000-000000000001", "completed", "accepted"),
    session("50000000-0000-4000-8000-000000000002", "completed", "rejected", "invalid_image"),
    session("50000000-0000-4000-8000-000000000003", "completed", "rejected", "image_too_large"),
    session("50000000-0000-4000-8000-000000000004", "completed", "failed", "retries_exhausted"),
    session("50000000-0000-4000-8000-000000000005", "completed", "pending"),
    session("50000000-0000-4000-8000-000000000006", "completed", "duplicate", "duplicate"),
  ]), id: "60000000-0000-4000-8000-000000000001" };
  return [one];
}

/** Each state the boards show, by name. */
export function scenario(name: string): { model: UploadModel; owner: boolean; eventSoFar: EventSoFar | null } {
  const owner = !name.includes("photographer");
  const soFar = owner ? EVENT_SO_FAR : null;
  const make = (model: UploadModel) => ({ model, owner, eventSoFar: soFar });
  switch (name) {
    case "loading":
      return make(base({ loaded: false, ready: false, open: false }));
    case "new":
    case "new-photographer":
      return make(base());
    case "closed":
    case "closed-photographer":
      return make(base({ open: false }));
    case "chosen": {
      const rows = Array.from({ length: 12 }, (_, i) => row(500 + i, "queued"));
      return make(base({ rows, capacityUsed: rows.length, selection: { added: 12, matched: 0, skipped: 0, full: 0 }, message: "12 added · 0 matched · 0 already selected or finished. " }));
    }
    case "issues": {
      const rows = Array.from({ length: 4 }, (_, i) => row(500 + i, "queued"));
      return make(base({ rows, capacityUsed: 4, selection: { added: 4, matched: 0, skipped: 1, full: 0 }, selectionIssues: [{ name: "IMG_2210.heic", size: 3 * MB, reason: "Choose JPEG or MPO originals (.jpg, .jpeg or .mpo)." }, { name: "SAMPLE_0999.jpg", size: 60 * MB, reason: "This file exceeds 50 MiB." }], message: "4 added · 0 matched · 1 already selected or finished. Choose JPEG or MPO originals (.jpg, .jpeg or .mpo). This file exceeds 50 MiB." }));
    }
    case "uploading":
    case "uploading-photographer": {
      const rows = uploadingRows();
      return make(base({ rows, batch: batch(rows), running: true, capacityUsed: rows.length, previousBatches: earlier(), previousTimes: { "60000000-0000-4000-8000-000000000001": Date.UTC(2026, 11, 13, 13, 40) } }));
    }
    case "finish": {
      const rows = [row(700, "accepted"), row(701, "accepted"), row(702, "awaiting"), row(703, "duplicate")];
      return make(base({ rows, batch: batch(rows), canSeal: true, capacityUsed: rows.length }));
    }
    case "done":
    case "done-photographer": {
      const rows = [row(800, "accepted"), row(801, "accepted"), row(802, "duplicate"), row(803, "rejected", { code: "invalid_image" }), row(804, "rejected", { code: "invalid_image" }), row(805, "rejected", { code: "image_too_large" }), row(806, "failed", { code: "processing_failed" })];
      return make(base({ rows, batch: batch(rows, "processing"), canNewBatch: true, capacityUsed: rows.length, previousBatches: earlier() }));
    }
    case "restored": {
      const rows = [row(900, "paused", { withFile: false }), row(901, "paused", { withFile: false }), row(902, "accepted", { withFile: false }), row(903, "aborted", { withFile: false }), row(904, "expired", { withFile: false })];
      return make(base({ rows, batch: batch(rows), capacityUsed: rows.length, message: "Saved batch verified. Reselect original files to resume unfinished transfers; completed parts will be reused." }));
    }
    case "verify-failed":
      return make(base({ ready: false, message: uploadMessage("unavailable") }));
    case "remote": {
      const rows = [row(950, "accepted")];
      const others = [session("70000000-0000-4000-8000-000000000001", "uploading"), session("70000000-0000-4000-8000-000000000002", "completed", "accepted")];
      return make(base({ rows, batch: batch(rows, "uploading", others), remote: others, capacityUsed: 3 }));
    }
    case "full": {
      const rows = [row(960, "accepted")];
      return make(base({ rows, batch: batch(rows), capacityUsed: MAX_FILES }));
    }
    case "toomany":
      return make(base({ chosen: 2500, message: uploadMessage("capacity") }));
    case "notloaded":
      return { model: base(), owner: true, eventSoFar: { ...EVENT_SO_FAR, lines: null } };
    case "notloaded-batch": {
      const rows = [row(990, "accepted")];
      return { model: base({ rows, batch: batch(rows), capacityUsed: 1 }), owner: true, eventSoFar: { ...EVENT_SO_FAR, lines: null } };
    }
    case "persist":
      return make(base({ loaded: false, ready: false, initError: "This browser won’t let fotosho save your place, so uploading can’t start. Allow this site to store data, then reload." }));
    default:
      if (name.startsWith("failure-")) {
        const rows = [row(980, "retryable", { error: name.slice(8) as never })];
        return make(base({ rows, batch: batch(rows), capacityUsed: 1, message: uploadMessage(name.slice(8) as never) }));
      }
      throw new Error(`unknown scenario ${name}`);
  }
}
