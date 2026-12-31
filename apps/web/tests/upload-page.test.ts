import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { before, describe, it } from "node:test";
import { MAX_FILES, VALIDATION_CODES, uploadMessage } from "../src/lib/upload-contract.ts";
import {
  CHECKS,
  CLOSE_WINDOW_CONFIRM,
  PROBLEMS,
  PROBLEM_CODES,
  batchLedger,
  batchStep,
  checkFor,
  earlierBatch,
  eventSoFar,
  failureOf,
  filterCounts,
  filterRows,
  issuePhrase,
  noticeFor,
  pageLine,
  problemFor,
  problemLine,
  reasonGroups,
  rowView,
  selectionLines,
  sendTotals,
  sizeLabel,
  tooManyChosen,
  windowBar,
  windowToApply,
} from "../src/lib/upload-page.ts";
import { batch, row, session } from "./fakes/upload-models.ts";

// P6-025: the round 21 upload page (StaffEventUpload*, docs/design/approved/pages/upload*.html).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const PAGE_DIR = "src/app/dashboard/o/[orgId]/events/[eventId]/upload";
const MB = 1024 * 1024;

describe("upload page wording (P6-025)", () => {
  it("words every upload problem code the contract has, keeping the raw code", () => {
    const union = /export type UploadErrorCode = ([^;]+);/.exec(read("src/lib/upload-contract.ts"))![1]!;
    const codes = [...union.matchAll(/"([a-z]+)"/g)].map((m) => m[1]!);
    assert.deepEqual([...codes].sort(), [...PROBLEM_CODES].sort());
    for (const code of codes) {
      const p = problemFor(code);
      assert.ok(p.title && p.todo, code);
      assert.equal(p.code, code);
      // The engine reports a failure as the contract's message; the page finds the code again.
      assert.deepEqual(failureOf(uploadMessage(code as never)), p);
    }
    assert.equal(PROBLEMS.storage.title, "Didn’t upload: the connection dropped or its link expired");
    assert.equal(problemLine("storage"), "The connection dropped or its link expired. Retry asks for a fresh link.");
    assert.equal(problemLine("conflict"), "The window closed, or the upload changed. Refresh, then retry.");
    // An unknown code still shows, as its raw code.
    assert.deepEqual(problemFor("brand_new"), { title: "The upload didn’t finish", todo: "Refresh and retry.", code: "brand_new" });
    assert.equal(failureOf("The upload operation could not finish. Refresh and retry.")?.code, "unknown");
    assert.equal(failureOf("Results refreshed."), null);
  });

  it("words every check code the API has", () => {
    assert.deepEqual(Object.keys(CHECKS).sort(), [...VALIDATION_CODES].sort());
    for (const code of VALIDATION_CODES) {
      const c = CHECKS[code];
      assert.ok(c.why && c.todo && c.todoMany && c.row, code);
    }
    assert.equal(CHECKS.invalid_image.row, "Not a readable JPEG. Export it again as JPEG and upload it again.");
    assert.equal(CHECKS.image_too_large.why, "Too big");
    assert.equal(CHECKS.retries_exhausted.why, "Couldn’t be checked");
    assert.equal(checkFor("something_new", "rejected").why, "Not accepted (something_new)");
    assert.equal(checkFor(null, "rejected").why, "Not a usable photo");
    assert.equal(checkFor(null, "failed").why, "Couldn’t be checked");
  });

  it("rewords every status message the engine writes, or shows it another way", () => {
    const engine = read("src/lib/upload-engine.ts");
    const literals = [...engine.matchAll(/this\.message = (?:[^"`;]*\? )?"([^"]+)"(?: : "([^"]+)")?/g)].flatMap((m) => [m[1]!, m[2]].filter(Boolean) as string[]);
    assert.ok(literals.length >= 12, "the engine's messages were read");
    for (const message of literals) {
      const worded = noticeFor(message);
      assert.ok(worded === null || worded !== message || failureOf(message), `unworded engine message: ${message}`);
    }
    assert.equal(noticeFor("Upload cancelled. Cancelled sessions still consume batch capacity."), "Upload cancelled.");
    assert.equal(noticeFor("12 added · 0 matched · 0 already selected or finished. "), null);
    assert.equal(noticeFor(uploadMessage("storage")), null, "failures are worded by failureOf");
  });

  it("hands the engine a new window state from the server once it stops sending (review round 1)", () => {
    // Closed by an owner while their own photos were sending: applied when sending stops.
    assert.equal(windowToApply(true, false, true), null);
    assert.equal(windowToApply(true, false, false), false);
    assert.equal(windowToApply(false, true, false), true);
    // An unchanged page value never undoes what the engine learned itself (a 409 on start).
    assert.equal(windowToApply(true, true, false), null);
    assert.equal(windowToApply(false, false, false), null);
    const panel = read("src/components/UploadPanel.tsx");
    assert.match(panel, /windowToApply\(appliedWindow\.current, initialWindowOpen, engine\.running\)/);
    assert.match(panel, /\}, \[engine, initialWindowOpen, running\]\);/);
  });

  it("words the window bar for each role, and the close confirmation", () => {
    // Simpler wording (owner, 24 Dec 2026): the bar says open or closed; only people who can't open it get a line.
    assert.deepEqual(windowBar(true, true), { title: "Uploads open", text: "" });
    assert.deepEqual(windowBar(true, false), { title: "Uploads open", text: "" });
    assert.deepEqual(windowBar(false, true), { title: "Uploads closed", text: "" });
    assert.deepEqual(windowBar(false, false), { title: "Uploads closed", text: "Ask the organizer to open them." });
    assert.equal(CLOSE_WINDOW_CONFIRM.title, "Close the upload window?");
    assert.equal(CLOSE_WINDOW_CONFIRM.points.length, 3);
    assert.match(CLOSE_WINDOW_CONFIRM.points[2], /doesn’t change whether the event is published/);
  });

  it("formats sizes, pages, the too-many line and refused files", () => {
    assert.equal(sizeLabel(0), "0 MB");
    assert.equal(sizeLabel(14.2 * MB), "14.2 MB");
    assert.equal(sizeLabel(2.1 * 1024 * MB), "2.1 GB");
    assert.equal(pageLine(0, 50, 1500), "1 to 50 of 1,500");
    assert.equal(pageLine(1, 50, 60), "51 to 60 of 60");
    assert.equal(pageLine(0, 50, 3), "1 to 3 of 3");
    assert.equal(tooManyChosen(2500), "You chose 2,500 photos; one upload takes 2,000, so none were added. Choose 2,000 or fewer.");
    assert.equal(issuePhrase("Choose JPEG or MPO originals (.jpg, .jpeg or .mpo)."), "isn’t JPEG or MPO");
    assert.equal(issuePhrase("This file exceeds 50 MiB."), "is over 50 MB");
    assert.equal(issuePhrase(uploadMessage("mismatch")), "isn’t the same photo you started with");
    const lines = selectionLines({ added: 1497, matched: 0, skipped: 1, full: 0 }, [{ name: "IMG_2210.heic", reason: "Choose JPEG or MPO originals (.jpg, .jpeg or .mpo)." }, { name: "SAMPLE_0999.jpg", reason: "This file exceeds 50 MiB." }]);
    assert.equal(lines.ok, "1,497 photos added. 1 already in this upload.");
    assert.equal(lines.problem, "2 photos weren’t added: IMG_2210.heic isn’t JPEG or MPO; SAMPLE_0999.jpg is over 50 MB.");
    assert.equal(selectionLines({ added: 1, matched: 0, skipped: 0, full: 0 }, []).problem, null);
    assert.match(selectionLines({ added: 0, matched: 0, skipped: 0, full: 3 }, []).problem!, /^3 photos weren’t added: 3 didn’t fit/);
  });
});

describe("upload page groupings (P6-025)", () => {
  it("reads each photo state as the boards do, the ones to fix first", () => {
    const rows = [row(1, "accepted"), row(2, "queued"), row(3, "rejected", { code: "invalid_image" }), row(4, "uploading"), row(5, "retryable", { error: "storage" }), row(6, "duplicate"), row(7, "awaiting"), row(8, "aborted"), row(9, "expired"), row(10, "failed", { code: "processing_failed" }), row(11, "paused", { withFile: false })];
    assert.deepEqual(filterRows(rows, "all").map(({ view }) => view.status), ["Didn’t upload", "Can’t be used", "Couldn’t be checked", "Ran out of time", rowView(rows[3]!).status, "Paused", "Waiting its turn", "Checking", "Already added", "Added", "Cancelled"]);
    assert.match(rowView(rows[3]!).status, /^Uploading, \d+%$/);
    assert.equal(rowView(rows[4]!).line, "The connection dropped or its link expired. Retry asks for a fresh link.");
    assert.equal(rowView(rows[2]!).line, CHECKS.invalid_image.row);
    assert.equal(rowView(rows[10]!).line, "Choose it again if the page reloaded.");
    assert.equal(rowView(row(12, "retryable", { cancelRequested: true })).status, "Cancel didn’t finish");
    // To fix: didn't upload, rejected, check didn't finish, ran out of time. Duplicates aren't counted.
    assert.deepEqual(filterCounts(rows), { fix: 4, still: 3, uploaded: 5, all: 11 });
    assert.deepEqual(filterRows(rows, "fix").map(({ row: r }) => r.plan.name), ["SAMPLE_0005.jpg", "SAMPLE_0003.jpg", "SAMPLE_0010.jpg", "SAMPLE_0009.jpg"]);
    const totals = sendTotals(rows);
    assert.equal(totals.total, 10, "cancelled photos are left out");
    assert.equal(totals.uploaded, 5);
  });

  it("knows the step, the ledger and the reasons of a batch", () => {
    assert.equal(batchStep({ rows: 0, batch: null, canSeal: false }), 1);
    assert.equal(batchStep({ rows: 3, batch: null, canSeal: false }), 2);
    assert.equal(batchStep({ rows: 3, batch: batch([]), canSeal: true }), 3);
    assert.equal(batchStep({ rows: 3, batch: batch([], "processing"), canSeal: false }), 4);
    const rows = [row(1, "accepted"), row(2, "rejected", { code: "invalid_image" }), row(3, "rejected", { code: "invalid_image" }), row(4, "failed", { code: "retries_exhausted" })];
    const b = batch(rows, "completed", [session("80000000-0000-4000-8000-000000000001", "completed", "rejected", "image_too_large")]);
    const open = batchLedger(b, { sealed: false, reasonsBelow: false });
    assert.deepEqual(open.map((l) => [l.what, l.n, l.tone]), [["Added", 1, "plain"], ["Checking", 0, "zero"], ["Already added", 0, "zero"], ["Can’t be used", 3, "warn"], ["Couldn’t be checked", 1, "warn"]]);
    assert.deepEqual(batchLedger(b, { sealed: true, reasonsBelow: true }).map((l) => l.what), ["Added", "Can’t be used", "Couldn’t be checked"]);
    assert.deepEqual(reasonGroups(rows, b.sessions.filter((s) => !rows.some((r) => r.plan.id === s.id))), [
      { why: "Not a readable JPEG", names: ["SAMPLE_0002.jpg", "SAMPLE_0003.jpg"], unnamed: 0, todo: "Export them again as JPEG." },
      { why: "Couldn’t be checked", names: ["SAMPLE_0004.jpg"], unnamed: 0, todo: "Upload it again; tell support if it keeps happening." },
      { why: "Too big", names: [], unnamed: 1, todo: CHECKS.image_too_large.todo },
    ]);
  });

  it("sums an earlier batch in counts, never file names", () => {
    const rows = [row(1, "accepted"), row(2, "rejected", { code: "invalid_image" }), row(3, "duplicate"), row(4, "awaiting"), row(5, "failed", { code: "transport_exhausted" }), row(6, "aborted")];
    const e = earlierBatch(batch(rows, "processing"));
    assert.deepEqual({ ...e, reasons: undefined }, { accepted: 1, arrived: 5, duplicate: 1, rejected: 1, failed: 1, checking: 1, notAccepted: 2, reasons: undefined });
    assert.equal(e.reasons, "Not a readable JPEG: 1. Couldn’t be checked: 1.");
    assert.doesNotMatch(JSON.stringify(e), /SAMPLE_|\.jpg/);
  });

  it("reads This event so far from the pipeline counts", () => {
    const lines = eventSoFar({ acceptedPhotoCount: 4812, publishedCount: 3950, processingCount: 850, processingFailedCount: 12 });
    assert.deepEqual(lines.map((l) => [l.n, l.what, l.warn]), [[4812, "photos accepted", false], [3950, "in the gallery", false], [850, "being prepared", false], [12, "couldn’t be prepared", true]]);
    assert.equal(eventSoFar({ acceptedPhotoCount: 1, publishedCount: 1, processingCount: 0, processingFailedCount: 0 })[3]!.warn, false);
  });
});

describe("upload page rendering (P6-025)", () => {
  let html: Record<string, string> = {};
  before(() => {
    // The project test runner uses react-server; render the client view in a plain React SSR process.
    const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "tests/fakes/render-upload.ts", "all"], { cwd: WEB, encoding: "utf8", maxBuffer: 32 * MB });
    assert.equal(result.status, 0, result.stderr);
    html = JSON.parse(result.stdout) as Record<string, string>;
  });
  const lime = (page: string) => (page.match(/hm-btn--primary/g) ?? []).length;

  it("shows at most one lime button in every state", () => {
    for (const [name, page] of Object.entries(html)) assert.ok(lime(page) <= 1, `${name}: ${lime(page)} lime buttons`);
    assert.equal(lime(html.chosen!), 1);
    assert.match(html.chosen!, /class="hm-btn hm-btn--primary"[^>]*>Start uploading</);
    assert.match(html.finish!, /class="hm-btn hm-btn--primary"[^>]*>Done</);
    assert.match(html.done!, /class="hm-btn hm-btn--primary"[^>]*>Upload more photos</);
    // Owner decision (24 Dec 2026): uploads open and close with a switch; closing still asks first.
    assert.match(html.closed!, /<button type="submit" role="switch" aria-checked="false" class="hm-up-switch" title="Open upload window"><span class="visually-hidden">Uploads<\/span><\/button>/);
    assert.match(html.uploading!, /class="hm-up-switch" aria-haspopup="dialog" role="switch" aria-checked="true"><span class="visually-hidden">Uploads<\/span>/);
    assert.equal(lime(html.closed!), 0);
  });

  it("sends the confirmation's buttons disabled, so nothing runs unasked before the script is ready (P6-066)", () => {
    assert.match(html.uploading!, /<button type="submit" disabled="" class="hm-up-switch"/);
    assert.match(html.uploading!, /<button type="submit" disabled="" class="hm-btn hm-btn--secondary hm-btn--small">Close upload window<\/button>/);
  });

  it("gives owners the window buttons and This event so far; photographers are told to ask", () => {
    assert.match(html.uploading!, /Close upload window/);
    assert.match(html.uploading!, /This event so far/);
    assert.match(html.uploading!, /Everyone’s uploads, as of 10:42\./);
    assert.match(html.uploading!, /See them in the photo library/);
    for (const name of ["uploading-photographer", "closed-photographer", "done-photographer", "new-photographer"]) {
      assert.doesNotMatch(html[name]!, /This event so far|Open upload window|Close upload window/, name);
    }
    assert.match(html["closed-photographer"]!, /Uploads closed/);
    assert.match(html["closed-photographer"]!, /Ask the organizer to open them\./);
    assert.match(html["uploading-photographer"]!, /Uploads open/);
    assert.match(html.closed!, /hm-up-win hm-up-win--shut/);
    assert.doesNotMatch(html.closed!, /Ask the organizer/);
  });

  it("points to Refresh only when it is on the page (review round 1)", () => {
    assert.match(html.new!, /as of 10:42\./);
    assert.match(html.notloaded!, /Not loaded\.<\/strong> Reload the page to try again\./);
    assert.doesNotMatch(html.notloaded!, /Refresh to try again/);
    assert.match(html["notloaded-batch"]!, /Not loaded\.<\/strong> Refresh to try again\./);
    assert.match(html["notloaded-batch"]!, />Refresh</);
  });

  it("draws a batch being uploaded: the count, the to-fix jump, the ledger and the list", () => {
    const page = html.uploading!;
    assert.match(page, /aria-labelledby="upload-heading"/);
    // Simpler upload (owner, 22 Dec 2026): no step bar; the batch shows where it stands.
    assert.doesNotMatch(page, /hm-up-steps/);
    assert.match(page, /<span class="hm-up-big">28<\/span><span>of 46 photos uploaded<\/span>/);
    assert.match(page, />Pause all</);
    assert.match(page, /2 photos to fix/);
    assert.match(page, /Results/);
    for (const label of ["To fix \\(2\\)", "Still to upload \\(17\\)", "Uploaded \\(28\\)", "All \\(46\\)"]) assert.match(page, new RegExp(label));
    assert.match(page, /role="region" aria-label="Photos on this page; scroll to see them all" tabindex="0"/);
    assert.match(page, /Didn’t upload<\/span><span class="hm-up-fwhy">The connection dropped or its link expired\. Retry asks for a fresh link\./);
    assert.match(page, /Not a readable JPEG\. Export it again as JPEG and upload it again\./);
    assert.match(page, /Waiting its turn/);
    assert.match(page, /Add more photos/);
    // The count toward the 2,000 limit shows only once an upload is over half full.
    assert.doesNotMatch(page, /of 2,000 photos/);
    assert.match(html.full!, /2,000 of 2,000 photos|This upload is full/);
    // The per-photo list folds away unless a photo needs fixing.
    assert.match(page, /<details class="hm-up-sec hm-up-files" id="hm-up-files" open="">/);
    assert.match(html.done!, /<details class="hm-up-sec hm-up-files" id="hm-up-files"/);
  });

  it("lists earlier batches in counts only, with a Why fold", () => {
    const page = html.uploading!;
    // Upload redesign (22 Dec 2026): earlier batches sit at the end of the page, after the batch's photos.
    const earlier = page.slice(page.indexOf('id="previous-batches-heading"'));
    assert.ok(page.indexOf('id="hm-up-files"') < page.indexOf('id="previous-batches-heading"'));
    assert.match(earlier, /<strong>1<\/strong> of 6 added/);
    assert.match(earlier, /Why 3 weren’t added/);
    assert.match(earlier, /Not a readable JPEG: 1\. Too big: 1\. Couldn’t be checked: 1\./);
    assert.match(earlier, /13 Dec 2026/);
    assert.doesNotMatch(earlier, /Moved here/);
    assert.doesNotMatch(earlier, /SAMPLE_|\.jpg|50000000-|60000000-/);
  });

  it("finishes a batch and words why photos weren't accepted", () => {
    assert.match(html.finish!, /All photos are uploaded\./);
    const done = html.done!;
    assert.match(done, /Done: 7 photos uploaded/);
    assert.doesNotMatch(done, /Here’s how they did/);
    assert.match(done, /<td>Not a readable JPEG<\/td><td>SAMPLE_0803\.jpg, SAMPLE_0804\.jpg<\/td><td>Export them again as JPEG\.<\/td>/);
    assert.match(done, /<td>Couldn’t be checked<\/td>/);
    assert.match(done, /Not usable; the reasons are below\./);
    assert.doesNotMatch(done, /Being checked/);
    assert.doesNotMatch(done, /Add more photos/);
  });

  it("covers the reload, other-tab, full, too-many, storage and loading states", () => {
    assert.match(html.restored!, /Your last upload was interrupted/);
    assert.match(html.restored!, /Choose it again if the page reloaded\./);
    assert.match(html.restored!, /Ran out of time/);
    assert.doesNotMatch(html.restored!, />Start uploading</, "nothing to send until the files are chosen again");
    assert.match(html.restored!, /Cancelled/);
    assert.match(html["verify-failed"]!, /Your last upload couldn’t be loaded/);
    assert.match(html["verify-failed"]!, /Forget it/);
    assert.match(html.remote!, /1 upload started in another tab or on another device|2 uploads started in another tab or on another device/);
    assert.match(html.remote!, /Cancel unfinished ones/);
    assert.doesNotMatch(html.remote!, /70000000-/);
    assert.match(html.full!, /This upload is full \(2,000 photos\)\. Select Done, then upload the rest\./);
    assert.doesNotMatch(html.full!, /Add more photos/);
    assert.match(html.toomany!, /You chose 2,500 photos; one upload takes 2,000, so none were added\./);
    assert.match(html.persist!, /This browser won’t let fotosho save your place/);
    assert.match(html.issues!, /4 photos added\. 1 already in this upload\./);
    assert.match(html.issues!, /2 photos weren’t added: IMG_2210\.heic isn’t JPEG or MPO; SAMPLE_0999\.jpg is over 50 MB\./);
    assert.match(html.loading!, /Loading…/);
    assert.match(html.loading!, /id="photo-files"[^>]*disabled/);
    assert.match(html.loading!, /aria-live="polite"/);
    assert.match(html.new!, /Drop photos here/);
    assert.match(html.new!, /JPEG, up to 50 MB each/);
    assert.doesNotMatch(html.new!, /Up to 2,000 photos at a time|What a photo needs/);
    // Upload redesign (22 Dec 2026): with nothing chosen, Choose photos is the one main action.
    assert.equal((html.new!.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(html.new!, /<label class="hm-btn hm-btn--primary hm-up-pick"><input id="photo-files"/);
    // Simpler wording (owner, 24 Dec 2026): no photo-rules fold; problems explain themselves.
    assert.doesNotMatch(html.new!, /hm-up-needsfold/);
    assert.doesNotMatch(html.new!.slice(html.new!.indexOf('class="hm-up-side"'), html.new!.indexOf("</section></div></div>")), /previous-batches-heading|hm-up-needs-heading/);
  });

  it("words every upload problem with its raw code", () => {
    for (const code of PROBLEM_CODES) {
      const page = html[`failure-${code}`]!;
      assert.ok(page.includes(PROBLEMS[code].title.replace(/’/g, "’")), code);
      assert.match(page, new RegExp(`<span class="hm-up-code">${code}</span>`), code);
    }
  });

  it("never shows tokens, storage addresses or engine jargon", () => {
    for (const [name, page] of Object.entries(html)) {
      assert.doesNotMatch(page, /Bearer|accessToken|https:|session slots|validation failed|Seal batch/i, name);
    }
  });
});

describe("upload page code (P6-025)", () => {
  const page = read(`${PAGE_DIR}/page.tsx`);
  const css = read(`${PAGE_DIR}/upload.css`);

  it("keeps the role gates: window control for owners and admins, event counts for review roles", () => {
    assert.match(page, /requireEvent\(orgId, eventId, "upload"\)/);
    assert.match(page, /uploadWindowControl\(org\.role, false\)/);
    assert.match(page, /if \(roleAllows\(org\.role, "review"\)\) \{[\s\S]*pipeline-progress/);
    assert.match(page, /name="intent" value=\{closeControl\.intent\}/);
    assert.match(page, /<ConfirmDialog[\s\S]*points=\{CLOSE_WINDOW_CONFIRM\.points\}/);
  });

  it("styles only hm- classes, without animation", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => m[1]!.split(/,(?![^(]*\))/).map((x) => x.trim())).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 50);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition|animation|letter-spacing: 0\.|font-variant: small-caps/);
    assert.match(plain, /\.hm-up-flist \{[^}]*max-height: 30rem/);
    assert.match(plain, /@media \(max-width: 60rem\) \{[\s\S]*\.hm-up-flist \{ max-height: 26rem/);
  });

  it("keeps a batch at 2,000", () => {
    assert.equal(MAX_FILES, 2000);
  });
});
