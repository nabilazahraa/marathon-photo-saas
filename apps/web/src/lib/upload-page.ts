/**
 * P6-025: the words and groupings of the round 21 upload page (StaffEventUpload*). Pure
 * helpers over what the upload engine and the API already report; nothing here talks to the
 * API, changes the upload protocol or decides what a role may do.
 */
import { MAX_FILES, uploadMessage, type UploadBatch, type UploadErrorCode, type UploadSession, type ValidationCode } from "./upload-contract.ts";
import type { FileState, UploadRow } from "./upload-engine.ts";

const count = (value: number) => Math.max(0, value).toLocaleString("en-GB");
const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
export { count as formatCount };

/** "14.2 MB", "2.1 GB": binary units, as the 50 MB limit is 50 MiB. */
export function sizeLabel(bytes: number): string {
  const mb = Math.max(0, bytes) / 1024 / 1024;
  if (mb === 0) return "0 MB";
  if (mb < 1024) return `${mb.toFixed(1)} MB`;
  return `${(mb / 1024).toFixed(1)} GB`;
}

/** Every upload problem the engine can report, worded as the states board words it. */
export const PROBLEMS: Record<UploadErrorCode, { title: string; todo: string }> = {
  storage: { title: "Didn’t upload: the connection dropped or its link expired", todo: "Retry asks for a fresh link." },
  unavailable: { title: "Upload service busy", todo: "Pause and try again in a few minutes." },
  conflict: { title: "The window closed, or the batch changed", todo: "Refresh results, then retry." },
  mismatch: { title: "This isn’t the same photo", todo: "Choose the exact original you started with." },
  capacity: { title: "This batch is full", todo: "A batch holds 2,000, cancelled ones included. Finish it and start a new one." },
  persistence: { title: "Your browser can’t save your place", todo: "Uploading paused. Allow this site to store data, then retry." },
  permission: { title: "You no longer have access to this event", todo: "Your role or event assignment may have changed. Ask the organizer." },
  authentication: { title: "You’ve been signed out", todo: "Sign in again, then come back to this event." },
  invalid: { title: "The request couldn’t be checked", todo: "Refresh the page." },
  etag: { title: "Storage didn’t confirm the upload", todo: "Retry. If it keeps happening, tell support." },
};
export const PROBLEM_CODES = Object.keys(PROBLEMS) as UploadErrorCode[];

export interface Problem {
  title: string;
  todo: string;
  /** The raw code, kept for support. */
  code: string;
}

/** A code the app does not know yet still shows, as its raw code. */
export function problemFor(code: string): Problem {
  const known = (PROBLEMS as Record<string, { title: string; todo: string }>)[code];
  return known ? { ...known, code } : { title: "The upload didn’t finish", todo: "Refresh results and retry.", code };
}

/** The line under a photo that didn't upload. */
export function problemLine(code: string): string {
  if (code === "storage") return "The connection dropped or its link expired. Retry asks for a fresh link.";
  const problem = problemFor(code);
  return `${problem.title}. ${problem.todo}`;
}

/**
 * The engine reports a failure as the contract's message for its code; this finds the code
 * again so the page can word it. Any other engine message is not a failure.
 */
export function failureOf(message: string): Problem | null {
  for (const code of PROBLEM_CODES) if (uploadMessage(code) === message) return problemFor(code);
  if (message === "The upload operation could not finish. Refresh results and retry.") return problemFor("unknown");
  return null;
}

interface CheckWording {
  /** Why it wasn't accepted (the states board). */
  why: string;
  /** What to do, for one photo and for several. */
  todo: string;
  todoMany: string;
  /** The line under the photo in the list. */
  row: string;
}

const AGAIN = "Upload it again; tell support if it keeps happening.";
const AGAIN_MANY = "Upload them again; tell support if they keep happening.";
const DIDNT_FINISH: CheckWording = { why: "Check didn’t finish", todo: AGAIN, todoMany: AGAIN_MANY, row: "The check didn’t finish. Upload it again in a new batch; tell support if it keeps happening." };

/** Every check code the API has (VALIDATION_CODES), worded as the states board words it. */
export const CHECKS: Record<ValidationCode, CheckWording> = {
  invalid_image: { why: "Not a readable JPEG", todo: "Export it again as JPEG.", todoMany: "Export them again as JPEG.", row: "Not a readable JPEG. Export it again as JPEG and upload it in a new batch." },
  unsupported_format: { why: "Not a supported JPEG", todo: "Export it as a standard JPEG (greyscale, RGB or CMYK).", todoMany: "Export them as standard JPEGs (greyscale, RGB or CMYK).", row: "Not a supported JPEG. Export it as a standard JPEG (greyscale, RGB or CMYK) and upload it in a new batch." },
  image_too_large: { why: "Too big", todo: "Over 40 megapixels, or saved in too many passes. Export it again as a standard JPEG of 40 megapixels or less.", todoMany: "Over 40 megapixels, or saved in too many passes. Export them again as standard JPEGs of 40 megapixels or less.", row: "Too big: over 40 megapixels, or saved in too many passes. Export it again as a standard JPEG of 40 megapixels or less and upload it in a new batch." },
  duplicate: { why: "Already in this event", todo: "Nothing to do.", todoMany: "Nothing to do.", row: "The same photo was uploaded before. Nothing to do." },
  authority_revoked: { why: "Your access to this event changed before it was checked", todo: "Ask the organizer to add you again, then upload it again.", todoMany: "Ask the organizer to add you again, then upload them again.", row: "Your access to this event changed before it was checked. Ask the organizer to add you again, then upload it in a new batch." },
  missing_original: { why: "The upload went missing before it was checked", todo: "Upload it again.", todoMany: "Upload them again.", row: "The upload went missing before it was checked. Upload it again in a new batch." },
  object_changed: { why: "The file changed while it was being checked", todo: "Upload it again.", todoMany: "Upload them again.", row: "The file changed while it was being checked. Upload it again in a new batch." },
  processing_failed: DIDNT_FINISH,
  retries_exhausted: DIDNT_FINISH,
  transport_exhausted: DIDNT_FINISH,
};

/** A check code the app does not know yet shows as its raw code. */
export function checkFor(code: string | null, status: "rejected" | "failed"): CheckWording & { code: string | null } {
  const known = code ? (CHECKS as Record<string, CheckWording>)[code] : undefined;
  if (known) return { ...known, code };
  if (status === "failed") return { ...DIDNT_FINISH, code };
  const why = code ? `Not accepted (${code})` : "Not a usable photo";
  return { why, todo: "Upload a new file in a new batch.", todoMany: "Upload new files in a new batch.", row: `${why}. Upload a new file in a new batch.`, code };
}

export type RowGroup = "fix" | "still" | "uploaded";
export type Tone = "bad" | "ok" | "muted" | "plain";
export interface RowView {
  /** Filters the row appears under (All always). */
  groups: RowGroup[];
  /** Order in the list: the ones to fix first. */
  rank: number;
  status: string;
  tone: Tone;
  line: string | null;
  /** Percent sent, while uploading. */
  percent: number | null;
}

const ARRIVED: FileState[] = ["awaiting", "accepted", "duplicate", "rejected", "failed"];
const STILL: FileState[] = ["queued", "creating", "uploading", "paused"];
export const arrived = (state: FileState) => ARRIVED.includes(state);

/** How one photo of this batch reads in the list. */
export function rowView(row: UploadRow): RowView {
  const percent = Math.min(100, Math.floor((row.loaded / Math.max(1, row.plan.size)) * 100));
  const groups = (extra: RowGroup[]): RowGroup[] => [...(arrived(row.state) ? (["uploaded"] as RowGroup[]) : []), ...extra];
  const code = row.session?.validationErrorCode ?? null;
  switch (row.state) {
    case "retryable":
      if (row.plan.cancelRequested) return { groups: ["fix"], rank: 0, status: "Cancel didn’t finish", tone: "bad", line: row.error ? `${problemLine(row.error)} Then retry the cancel.` : "Retry the cancel.", percent: null };
      return { groups: ["fix"], rank: 0, status: "Didn’t upload", tone: "bad", line: problemLine(row.error ?? "unavailable"), percent: null };
    case "rejected":
      return { groups: groups(["fix"]), rank: 1, status: "Rejected", tone: "bad", line: checkFor(code, "rejected").row, percent: null };
    case "failed":
      return { groups: groups(["fix"]), rank: 2, status: "Check didn’t finish", tone: "bad", line: checkFor(code, "failed").row, percent: null };
    case "expired":
      return { groups: ["fix"], rank: 3, status: "Ran out of time", tone: "bad", line: "It started more than 24 hours ago. Upload it again in a new batch.", percent: null };
    case "uploading":
      return { groups: ["still"], rank: 10, status: `Uploading, ${percent}%`, tone: "plain", line: null, percent };
    case "creating":
      return { groups: ["still"], rank: 11, status: "Starting", tone: "plain", line: null, percent: null };
    case "paused":
      return { groups: ["still"], rank: 12, status: "Paused", tone: "plain", line: row.file ? null : "Choose it again if the page reloaded.", percent: null };
    case "queued":
      return { groups: ["still"], rank: 13, status: "Waiting its turn", tone: "muted", line: null, percent: null };
    case "awaiting":
      return { groups: groups([]), rank: 20, status: "Uploaded, being checked", tone: "plain", line: null, percent: null };
    case "duplicate":
      return { groups: groups([]), rank: 21, status: "Already in this event", tone: "muted", line: null, percent: null };
    case "accepted":
      return { groups: groups([]), rank: 22, status: "Accepted", tone: "ok", line: null, percent: null };
    case "aborted":
      return { groups: [], rank: 30, status: "Cancelled", tone: "muted", line: null, percent: null };
  }
}

export const FILTERS: { key: RowGroup | "all"; label: string }[] = [
  { key: "fix", label: "To fix" },
  { key: "still", label: "Still to upload" },
  { key: "uploaded", label: "Uploaded" },
  { key: "all", label: "All" },
];
export type Filter = (typeof FILTERS)[number]["key"];

/** Rows for one filter, the ones to fix first; the list keeps the order photos were chosen otherwise. */
export function filterRows(rows: readonly UploadRow[], filter: Filter): { row: UploadRow; view: RowView }[] {
  return rows
    .map((row, index) => ({ row, view: rowView(row), index }))
    .filter(({ view }) => filter === "all" || view.groups.includes(filter))
    .sort((a, b) => a.view.rank - b.view.rank || a.index - b.index)
    .map(({ row, view }) => ({ row, view }));
}

export function filterCounts(rows: readonly UploadRow[]): Record<Filter, number> {
  const counts: Record<Filter, number> = { fix: 0, still: 0, uploaded: 0, all: rows.length };
  for (const row of rows) for (const group of rowView(row).groups) counts[group]++;
  return counts;
}

/** "Photos 1 to 50 of 1,500, the ones to fix first." */
export function pageLine(page: number, pageSize: number, total: number): string {
  if (!total) return "No photos here.";
  const first = page * pageSize + 1;
  const last = Math.min(total, (page + 1) * pageSize);
  const shown = last - first + 1;
  return `Photos ${count(first)} to ${count(last)} of ${count(total)}, the ones to fix first.${shown > 8 ? ` Scroll the list to see all ${count(shown)}.` : ""}`;
}

/** The batch's numbers: photos uploaded of the photos in it, and bytes sent. Cancelled photos are left out. */
export function sendTotals(rows: readonly UploadRow[]): { uploaded: number; total: number; sent: number; size: number } {
  const live = rows.filter((row) => row.state !== "aborted");
  return {
    uploaded: live.filter((row) => arrived(row.state)).length,
    total: live.length,
    sent: live.reduce((n, row) => n + row.loaded, 0),
    size: live.reduce((n, row) => n + row.plan.size, 0),
  };
}

export interface LedgerLine {
  key: "accepted" | "checking" | "duplicate" | "rejected" | "failed";
  n: number;
  what: string;
  then: string;
  tone: "warn" | "zero" | "quiet" | "plain";
}

/** What happened to the photos that arrived, from the batch's own counts. */
export function batchLedger(batch: UploadBatch, { sealed, reasonsBelow }: { sealed: boolean; reasonsBelow: boolean }): LedgerLine[] {
  const lines: LedgerLine[] = [
    { key: "accepted", n: batch.originalCount, what: "Accepted", then: "In the event. They go to the photo library once prepared.", tone: batch.originalCount ? "plain" : "zero" },
    { key: "checking", n: batch.validationPendingCount, what: "Being checked", then: "Refresh results to see how they did; this page doesn’t update on its own.", tone: batch.validationPendingCount ? "plain" : "zero" },
    { key: "duplicate", n: batch.duplicateCount, what: "Already in this event", then: "The same photo was uploaded before. Nothing to do.", tone: batch.duplicateCount ? "quiet" : "zero" },
    { key: "rejected", n: batch.rejectedCount, what: "Rejected", then: reasonsBelow ? "Not usable; the reasons are below." : "Not a usable photo; see the reasons in the photos below.", tone: batch.rejectedCount ? "warn" : "zero" },
    { key: "failed", n: batch.validationFailedCount, what: "Check didn’t finish", then: plural(batch.validationFailedCount, "Upload it again in a new batch.", "Upload these again in a new batch."), tone: batch.validationFailedCount ? "warn" : "zero" },
  ];
  return sealed ? lines.filter((line) => line.n > 0 || line.key === "accepted") : lines;
}

export interface ReasonGroup {
  why: string;
  names: string[];
  /** Photos from another tab or device, which this browser has no names for. */
  unnamed: number;
  todo: string;
}

/** The photos of a finished batch that weren't accepted, grouped by reason (the done board). */
export function reasonGroups(rows: readonly UploadRow[], others: readonly UploadSession[]): ReasonGroup[] {
  const groups = new Map<string, { why: string; names: string[]; unnamed: number; todo: string; todoMany: string }>();
  const add = (why: string, todo: string, todoMany: string, name: string | null) => {
    const group = groups.get(why) ?? { why, names: [], unnamed: 0, todo, todoMany };
    if (name === null) group.unnamed++;
    else group.names.push(name);
    groups.set(why, group);
  };
  for (const row of rows) {
    if (row.state === "rejected" || row.state === "failed") {
      const check = checkFor(row.session?.validationErrorCode ?? null, row.state);
      add(check.why, check.todo, check.todoMany, row.plan.name);
    } else if (row.state === "expired") add("Ran out of time", "Upload it again in a new batch.", "Upload them again in a new batch.", row.plan.name);
  }
  for (const session of others) {
    if (session.validationStatus === "rejected" || session.validationStatus === "failed") {
      const check = checkFor(session.validationErrorCode, session.validationStatus);
      add(check.why, check.todo, check.todoMany, null);
    }
  }
  return [...groups.values()].map(({ why, names, unnamed, todo, todoMany }) => ({ why, names, unnamed, todo: names.length + unnamed === 1 ? todo : todoMany }));
}

export type Step = 1 | 2 | 3 | 4;

/** Where the batch is: 1 choose, 2 upload, 3 finish, 4 finished. */
export function batchStep({ rows, batch, canSeal }: { rows: number; batch: UploadBatch | null; canSeal: boolean }): Step {
  if (batch && batch.status !== "uploading") return 4;
  if (canSeal) return 3;
  if (rows > 0 || (batch && batch.sessions.length > 0)) return 2;
  return 1;
}

export const STEPS = [
  { title: "Choose photos", note: `Up to ${count(MAX_FILES)} a batch` },
  { title: "Upload", note: "Keep this tab open" },
  { title: "Finish the batch", note: "Checking carries on after" },
] as const;

/** The upload window bar: what it means for this person. */
export function windowBar(open: boolean, canControl: boolean): { title: string; text: string } {
  if (open) {
    return { title: "Upload window open", text: canControl ? "Photographers added to this event, owners and admins can upload now." : "You can upload to this event now." };
  }
  return {
    title: "Upload window closed",
    text: canControl
      ? "Nobody can start a batch or send photos, owners and admins included. You can still finish a batch, cancel uploads and refresh results."
      : "Nobody can start a batch or send photos. Ask the event’s organizer to open it. You can still finish your batch, cancel uploads and refresh results.",
  };
}

export const CLOSE_WINDOW_CONFIRM = {
  title: "Close the upload window?",
  body: "Nobody, owners and admins included, can start a batch or send photos while it’s closed.",
  points: [
    "Photos being sent stop, yours and every photographer’s, and can’t be sent until it opens again.",
    "Photos already uploaded stay, and checking carries on. Batches can still be finished.",
    "It doesn’t change whether the event is published.",
  ],
} as const;

/** The rules of a photo, from the contract and the worker's checks. */
export const PHOTO_NEEDS = [
  "JPEG or MPO originals, up to 50 MB and 40 megapixels each.",
  `Up to ${count(MAX_FILES)} photos a batch. Finish one, then start the next.`,
  "Keep this tab open while photos send. Pausing keeps your place.",
  "If the page reloads, choose the same photos again: parts already sent are reused.",
  "An upload must finish within 24 hours of starting.",
] as const;

/** A file the browser refused before upload, in a few words (fileProblem's reasons). */
export function issuePhrase(reason: string): string {
  if (reason === "Empty files cannot be uploaded.") return "is empty";
  if (reason === "This file exceeds 50 MiB.") return "is over 50 MB";
  if (reason.startsWith("Choose JPEG or MPO originals")) return "isn’t JPEG or MPO";
  if (reason.startsWith("Use a filename of 1–255 characters")) return "has a name that can’t be used (1 to 255 characters, no slashes)";
  if (reason === uploadMessage("mismatch")) return "isn’t the same photo you started with";
  return reason.replace(/\.$/, "").replace(/^./, (c) => c.toLowerCase());
}

export interface Selection {
  added: number;
  matched: number;
  skipped: number;
  full: number;
}

/** What happened to the photos just chosen. */
export function selectionLines(selection: Selection, issues: readonly { name: string; reason: string }[]): { ok: string; problem: string | null } {
  const parts = [`${count(selection.added)} ${plural(selection.added, "photo", "photos")} added.`];
  if (selection.matched) parts.push(`${count(selection.matched)} matched to your saved batch.`);
  if (selection.skipped) parts.push(`${count(selection.skipped)} already uploaded in this batch.`);
  const refused = issues.length + selection.full;
  if (!refused) return { ok: parts.join(" "), problem: null };
  const shown = issues.slice(0, 10).map((issue) => `${issue.name} ${issuePhrase(issue.reason)}`);
  if (issues.length > 10) shown.push(`${count(issues.length - 10)} more`);
  if (selection.full) shown.push(`${count(selection.full)} didn’t fit: this batch can’t take more photos; finish it and start a new batch`);
  return { ok: parts.join(" "), problem: `${count(refused)} ${plural(refused, "photo wasn’t", "photos weren’t")} added: ${shown.join("; ")}.` };
}

/** More than a batch takes, chosen at once: none are added. */
export function tooManyChosen(chosen: number): string {
  return `You chose ${count(chosen)} photos; a batch takes ${count(MAX_FILES)}, so none were added. Choose ${count(MAX_FILES)} or fewer.`;
}

export interface EarlierBatch {
  accepted: number;
  arrived: number;
  duplicate: number;
  rejected: number;
  failed: number;
  checking: number;
  notAccepted: number;
  /** "Not a readable JPEG: 4. Too big: 2." Counts only, never file names. */
  reasons: string;
}

/** One earlier batch, in counts. */
export function earlierBatch(batch: UploadBatch): EarlierBatch {
  const reasons = new Map<string, number>();
  for (const session of batch.sessions) {
    if (session.validationStatus !== "rejected" && session.validationStatus !== "failed") continue;
    const why = checkFor(session.validationErrorCode, session.validationStatus).why;
    reasons.set(why, (reasons.get(why) ?? 0) + 1);
  }
  return {
    accepted: batch.originalCount,
    arrived: batch.sessions.filter((session) => session.status === "completed").length,
    duplicate: batch.duplicateCount,
    rejected: batch.rejectedCount,
    failed: batch.validationFailedCount,
    checking: batch.validationPendingCount,
    notAccepted: batch.rejectedCount + batch.validationFailedCount,
    reasons: [...reasons].map(([why, n]) => `${why}: ${count(n)}.`).join(" "),
  };
}

export interface EventSoFarLine {
  n: number;
  what: string;
  warn: boolean;
}

/** This event so far (owners and admins): every batch, from every photographer. */
export function eventSoFar(progress: { acceptedPhotoCount: number; publishedCount: number; processingCount: number; processingFailedCount: number }): EventSoFarLine[] {
  return [
    { n: progress.acceptedPhotoCount, what: "photos accepted", warn: false },
    { n: progress.publishedCount, what: "in the gallery", warn: false },
    { n: progress.processingCount, what: "being prepared", warn: false },
    { n: progress.processingFailedCount, what: "couldn’t be prepared", warn: progress.processingFailedCount > 0 },
  ];
}

export { plural };

/**
 * The engine's own status messages, in the page's words. Null hides a message the page
 * already shows another way (the send block, the saved-batch note, the selection lines).
 * Failures are worded by failureOf; anything else unknown shows as the engine wrote it.
 */
const NOTICES: Record<string, string | null> = {
  "Saved batch verified. Reselect original files to resume unfinished transfers; completed parts will be reused.": null,
  "Checking file identity…": null,
  "Uploading. Transfers are separate from image validation.": null,
  "Reselect the exact originals for unfinished uploads.": "Choose the same photos again to carry on.",
  "Local recovery metadata forgotten. Existing server sessions are not aborted or removed.": "Forgotten on this browser. Uploads already on the server stay.",
  "Cancelled locally; no session exists in the authorized batch snapshot. Sealing will recheck for late creation.": "Upload cancelled. It never reached the server; finishing the batch checks again.",
  "This transfer already completed. Its validation result can be refreshed.": "This photo had already arrived, so it wasn’t cancelled. Refresh results to see how it did.",
  "Upload cancelled. Cancelled sessions still consume batch capacity.": "Upload cancelled. It still takes one of the batch’s 2,000 places.",
  "Upload window and validation results refreshed.": "Results refreshed.",
  "Batch sealed. Background validation and processing may still be pending.": "Batch finished. Photos still being checked carry on.",
  "Ready for a new batch. Earlier results remain available through previous-batch review.": "Ready for a new batch. The last one is in Earlier batches.",
  "Some previous batches are no longer available to you. Their saved data was not displayed.": "Some earlier batches are no longer available to you, so they aren’t shown.",
  "Previous batch results refreshed from the server.": "Earlier batches refreshed.",
};
export const SELECTION_MESSAGE = /^\d+ added · \d+ matched · \d+ already selected or finished\./;

export function noticeFor(message: string): string | null {
  if (!message || SELECTION_MESSAGE.test(message) || failureOf(message)) return null;
  return Object.hasOwn(NOTICES, message) ? (NOTICES[message] ?? null) : message;
}

/** The browser event the upload panel sends after Refresh results (components/UploadRefresh.tsx). */
export const UPLOAD_REFRESHED = "fotosho:upload-refreshed";

/**
 * The window state to hand the upload engine, or null for none. Only a server value that
 * changed since the engine last took one is applied (so a stale page value never undoes what
 * the engine learned itself), and only once the engine is not sending: a change made while
 * photos were sending is applied when they stop.
 */
export function windowToApply(lastApplied: boolean, server: boolean, running: boolean): boolean | null {
  if (running || server === lastApplied) return null;
  return server;
}
