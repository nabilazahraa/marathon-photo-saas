import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { ApiError, createApiClient } from "../src/lib/api-client.ts";
import {
  MAX_RUNNER_PAGE,
  MAX_RUNNER_PHOTO_PAGE,
  MAX_WAITING_PAGE,
  NOT_ME_REASON,
  RUNNER_MATCH_BATCH,
  RUNNER_PAGE_SIZE,
  RUNNER_PHOTO_PAGE_SIZE,
  STORED_DEFAULT_REASONS,
  WAITING_PAGE_SIZE,
  confidenceLine,
  firstName,
  foundByLabel,
  groupMatches,
  historyLine,
  historyNewestFirst,
  historyTime,
  matchRunnersPath,
  matchState,
  parsePage,
  parseRunnerPages,
  parseRunnerView,
  plural,
  registrationNote,
  reviewFlash,
  runnerHref,
  runnerListHref,
  runnerListQuery,
  runnerName,
  runnerReturnPath,
  tileActions,
  tileTag,
  watchFailures,
} from "../src/lib/match-review.ts";
import { ERRORS, NOTICES, errorCodeFor } from "../src/lib/notices.ts";
import { FormError } from "../src/lib/forms.ts";
import { matchesPath, parseReviewForm } from "../src/lib/photo-library.ts";

const ORG = "10000000-0000-4000-8000-000000000001";
const EVENT = "20000000-0000-4000-8000-000000000001";
const RUNNER = "30000000-0000-4000-8000-000000000001";
const MATCH = "40000000-0000-4000-8000-000000000001";
const CURSOR = "50000000-0000-4000-8000-000000000001";
const base = `/dashboard/o/${ORG}/events/${EVENT}/review`;
const WEB = fileURLToPath(new URL("..", import.meta.url));
const REVIEW = join(WEB, "src/app/dashboard/o/[orgId]/events/[eventId]/review");
// Line endings normalised, so the source checks do not depend on how the checkout stores them.
const read = (path: string) => readFileSync(join(REVIEW, path), "utf8").replace(/\r\n/g, "\n");

const match = (overrides: Partial<Parameters<typeof matchState>[0]> = {}) => ({
  decision: "candidate" as const,
  reviewedAt: null,
  isActive: true,
  outdated: false,
  shownWithoutReview: false,
  hiddenByRunner: false,
  ...overrides,
});

describe("runner list URL", () => {
  it("defaults to the waiting view and page 1", () => {
    assert.equal(parseRunnerView({}), "waiting");
    assert.equal(parseRunnerView({ view: "all" }), "all");
    assert.equal(parseRunnerView({ view: ["all", "waiting"] }), "all");
    assert.equal(parseRunnerView({ view: "anything" }), "waiting");
    assert.equal(parsePage({}), 1);
    assert.equal(parsePage({ page: "3" }), 3);
    for (const bad of ["0", "-1", "1.5", "abc", "1e3", ""]) assert.equal(parsePage({ page: bad }), 1, bad);
    assert.equal(parsePage({ page: "9999999" }), MAX_RUNNER_PAGE);
  });

  it("builds the API query and links without empty values", () => {
    assert.deepEqual(runnerListQuery("waiting", 1), { waiting: "true", limit: String(RUNNER_PAGE_SIZE), offset: "0" });
    assert.deepEqual(runnerListQuery("all", 3), { limit: String(RUNNER_PAGE_SIZE), offset: String(2 * RUNNER_PAGE_SIZE) });
    assert.ok((MAX_RUNNER_PAGE - 1) * RUNNER_PAGE_SIZE <= 100_000);
    // Each group's pages cover one batch of matches (the API's limit maximum is 100).
    assert.ok(RUNNER_MATCH_BATCH <= 100 && MAX_RUNNER_PHOTO_PAGE * RUNNER_PHOTO_PAGE_SIZE >= RUNNER_MATCH_BATCH);
    assert.ok(MAX_WAITING_PAGE * WAITING_PAGE_SIZE >= RUNNER_MATCH_BATCH);
    // Round 23: waiting photos are set large, 6 to a page; the tiles 12.
    assert.equal(WAITING_PAGE_SIZE, 6);
    assert.equal(RUNNER_PHOTO_PAGE_SIZE, 12);
    assert.equal(runnerListHref(base, "waiting"), base);
    assert.equal(runnerListHref(base, "all", 2), `${base}?view=all&page=2`);
    assert.equal(runnerHref(base, RUNNER), `${base}/runners/${RUNNER}`);
    assert.equal(runnerHref(base, RUNNER, { page: 2 }), `${base}/runners/${RUNNER}?page=2`);
    assert.equal(
      runnerHref(base, RUNNER, { view: "all", cursor: CURSOR, wpage: 2, page: 1, opage: 3, correct: MATCH, history: MATCH, anchor: `match-${MATCH}` }),
      `${base}/runners/${RUNNER}?view=all&cursor=${CURSOR}&wpage=2&opage=3&correct=${MATCH}&history=${MATCH}#match-${MATCH}`,
    );
  });

  it("reads each group's page from the URL, within one batch", () => {
    assert.deepEqual(parseRunnerPages({}), { wpage: 1, page: 1, opage: 1 });
    assert.deepEqual(parseRunnerPages({ wpage: "3", page: "2", opage: "4" }), { wpage: 3, page: 2, opage: 4 });
    assert.deepEqual(parseRunnerPages({ wpage: "999", page: "999", opage: "x" }), { wpage: MAX_WAITING_PAGE, page: MAX_RUNNER_PHOTO_PAGE, opage: 1 });
  });

  it("returns review actions to the runner's photos, or to the list", () => {
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: CURSOR, matchId: MATCH, view: "all" }),
      `${base}/runners/${RUNNER}?view=all&cursor=${CURSOR}#match-${MATCH}`,
    );
    assert.equal(runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: null, matchId: null, view: null }), `${base}/runners/${RUNNER}`);
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: null, matchId: MATCH, view: null, wpage: "2", page: "3", opage: "4" }),
      `${base}/runners/${RUNNER}?wpage=2&page=3&opage=4#match-${MATCH}`,
    );
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: null, matchId: null, view: null, page: "999", wpage: "999" }),
      `${base}/runners/${RUNNER}?wpage=${MAX_WAITING_PAGE}&page=${MAX_RUNNER_PHOTO_PAGE}`,
    );
    assert.equal(runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: null, matchId: null, view: null, page: "x", opage: null }), `${base}/runners/${RUNNER}`);
    assert.equal(runnerReturnPath(ORG, EVENT, { runner: null, cursor: CURSOR, matchId: MATCH, view: "all" }), `${base}?view=all`);
    // Nothing that is not a UUID reaches the redirect.
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: "https://evil.example", cursor: "x?y", matchId: "a#b", view: "<x>" }),
      base,
    );
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: "../x", matchId: "x#y", view: "all", wpage: "1#x" }),
      `${base}/runners/${RUNNER}?view=all`,
    );
  });
});

describe("match state in plain words (round 23)", () => {
  it("names every state the API can report", () => {
    assert.equal(matchState(match()).key, "waiting");
    assert.equal(matchState(match()).label, "Waiting for you");
    assert.equal(matchState(match({ shownWithoutReview: true })).label, "Shown");
    const approved = matchState(match({ decision: "approved", reviewedAt: "2026-12-14T10:00:00Z" }));
    assert.deepEqual([approved.label, approved.hint], ["Approved", "Approved by staff."]);
    const rejected = matchState(match({ decision: "rejected", reviewedAt: "2026-12-14T10:00:00Z" }));
    assert.deepEqual([rejected.label, rejected.hint], ["Rejected", "You or a colleague rejected it."]);
    assert.equal(matchState(match({ decision: "rejected", reviewedAt: null, hiddenByRunner: true })).label, "Hidden by runner");
    // Unreviewed rejections that are not the runner's are automatic (consent withdrawn, withdrawn runner).
    assert.equal(matchState(match({ decision: "rejected", reviewedAt: null })).label, "Removed automatically");
    const stale = matchState(match({ decision: "approved", reviewedAt: "t", outdated: true }));
    assert.deepEqual([stale.key, stale.hint], ["outdated", "Being re-checked after a roster or bib change."]);
    const gone = matchState(match({ decision: "approved", reviewedAt: "t", isActive: false }));
    assert.equal(gone.label, "No longer matches");
    assert.match(gone.hint, /Approved earlier/);
    assert.equal(matchState(match({ shownWithoutReview: true, outdated: true })).key, "outdated");
    assert.equal(matchState(match({ isActive: false, outdated: true })).key, "outdated");
    // An outdated match is never "waiting": only current candidates wait for staff.
    assert.notEqual(matchState(match({ outdated: true })).key, "waiting");
    // The board never uses "her"/"she": the app doesn't know a runner's pronouns.
    const source = readFileSync(join(WEB, "src/lib/match-review.ts"), "utf8");
    assert.doesNotMatch(source, /\b(she|her|hers)\b/i);
  });

  it("groups photos by who sees what, keeping the API order", () => {
    const items = [
      { ...match({ shownWithoutReview: true }), id: "a" },
      { ...match(), id: "b" },
      { ...match({ decision: "rejected", reviewedAt: "t" }), id: "c" },
      { ...match({ decision: "approved", reviewedAt: "t" }), id: "d" },
      { ...match(), id: "e" },
      { ...match({ outdated: true }), id: "f" },
      { ...match({ isActive: false }), id: "g" },
      { ...match({ decision: "rejected", hiddenByRunner: true }), id: "h" },
    ];
    const groups = groupMatches(items);
    assert.deepEqual(groups.waiting.map((m) => m.id), ["b", "e"]);
    assert.deepEqual(groups.matched.map((m) => m.id), ["a", "d"]);
    assert.deepEqual(groups.off.map((m) => m.id), ["c", "f", "g", "h"]);
  });

  it("tags a matched photo the runner can't see as not published", () => {
    assert.deepEqual(tileTag({ currentEligibility: true }, matchState(match({ shownWithoutReview: true }))), { label: "Shown", tone: "ok", unpublished: false });
    assert.deepEqual(tileTag({ currentEligibility: false }, matchState(match({ shownWithoutReview: true }))), { label: "Not published", tone: "off", unpublished: true });
    assert.deepEqual(tileTag({ currentEligibility: false }, matchState(match({ decision: "approved", reviewedAt: "t" }))), {
      label: "Approved, not published",
      tone: "off",
      unpublished: true,
    });
    // Rejected photos are never "not published": they aren't shown anyway.
    assert.equal(tileTag({ currentEligibility: false }, matchState(match({ decision: "rejected", reviewedAt: "t" }))).label, "Rejected");
  });

  it("gives each photo only the buttons the API allows", () => {
    const bib = { sourceKind: "bib" as const, detectedBibId: MATCH, decision: "candidate" as const };
    const face = { sourceKind: "face" as const, detectedBibId: null, decision: "candidate" as const };
    const waiting = matchState(match());
    assert.deepEqual(tileActions(bib, waiting, true), { approve: true, reject: true, undo: false, fix: true });
    // A withdrawn or disputed runner's photos can't be approved (the API refuses), only rejected.
    assert.deepEqual(tileActions(bib, waiting, false), { approve: false, reject: true, undo: false, fix: true });
    // Face matches are never approved by hand, and have no bib to fix.
    assert.deepEqual(tileActions(face, waiting, true), { approve: false, reject: true, undo: false, fix: false });
    assert.deepEqual(tileActions({ sourceKind: "manual", detectedBibId: null, decision: "candidate" }, waiting, true), { approve: true, reject: true, undo: false, fix: false });
    assert.deepEqual(tileActions(bib, matchState(match({ shownWithoutReview: true })), true), { approve: false, reject: true, undo: false, fix: true });
    assert.deepEqual(tileActions(bib, matchState(match({ decision: "approved", reviewedAt: "t" })), true), { approve: false, reject: false, undo: true, fix: true });
    assert.deepEqual(tileActions(bib, matchState(match({ decision: "rejected", reviewedAt: "t" })), true), { approve: false, reject: false, undo: true, fix: true });
    // Never override the runner's own "This isn't me" or an automatic removal; no Fix the bib either.
    for (const state of [matchState(match({ decision: "rejected", hiddenByRunner: true })), matchState(match({ decision: "rejected" }))]) {
      assert.deepEqual(tileActions(bib, state, true), { approve: false, reject: false, undo: false, fix: false });
    }
    // Out of date and no longer matching: Fix the bib only for a candidate...
    for (const state of [matchState(match({ outdated: true })), matchState(match({ isActive: false }))]) {
      assert.deepEqual(tileActions(bib, state, true), { approve: false, reject: false, undo: false, fix: true });
    }
    // ...but an old approval keeps Undo (review round 1), with Fix the bib where there is a bib.
    for (const state of [
      matchState(match({ decision: "approved", reviewedAt: "t", outdated: true })),
      matchState(match({ decision: "approved", reviewedAt: "t", isActive: false })),
    ]) {
      assert.deepEqual(tileActions({ ...bib, decision: "approved" }, state, true), { approve: false, reject: false, undo: true, fix: true });
      assert.deepEqual(tileActions({ ...face, decision: "approved" }, state, true), { approve: false, reject: false, undo: true, fix: false });
    }
  });

  it("words the reading's confidence, the first reading's once fixed", () => {
    assert.equal(confidenceLine({ bibCandidate: "1042", correctedBibNumber: null, detectionConfidence: 62.4 }), "Read with 62% confidence");
    assert.equal(confidenceLine({ bibCandidate: "1042", correctedBibNumber: null, detectionConfidence: null }), "No confidence recorded for this reading");
    assert.equal(
      confidenceLine({ bibCandidate: "1048", correctedBibNumber: "1042", detectionConfidence: 48 }),
      "Fixed by staff. First read as 1048, with 48% confidence.",
    );
    assert.equal(
      confidenceLine({ bibCandidate: "1048", correctedBibNumber: "1042", detectionConfidence: null }),
      "Fixed by staff. First read as 1048; no confidence was recorded.",
    );
    assert.equal(confidenceLine({ bibCandidate: "1", correctedBibNumber: null, detectionConfidence: 140 }), "No confidence recorded for this reading");
  });

  it("words the history, leaving out the reasons the app stores by itself", () => {
    assert.deepEqual(historyLine({ fromDecision: null, toDecision: "candidate", reason: null }), { label: "Matched", note: null });
    assert.deepEqual(historyLine({ fromDecision: "candidate", toDecision: "approved", reason: "Clear bib on the vest" }), { label: "Approved", note: "Clear bib on the vest" });
    assert.deepEqual(historyLine({ fromDecision: "candidate", toDecision: "approved", reason: "Approved in match review" }), { label: "Approved", note: null });
    assert.deepEqual(historyLine({ fromDecision: "candidate", toDecision: "rejected", reason: NOT_ME_REASON }), { label: "Hidden by runner", note: null });
    assert.deepEqual(historyLine({ fromDecision: "approved", toDecision: "candidate", reason: "Reset to candidate in match review" }), { label: "Undone", note: null });
    assert.deepEqual(historyLine({ fromDecision: "candidate", toDecision: "rejected", reason: "  " }), { label: "Rejected", note: null });
    // The defaults are the ones the review form stores when no note is given.
    for (const action of ["approve", "reject", "reset"]) {
      const form = new FormData();
      for (const [k, v] of Object.entries({ action, matchId: MATCH, expectedDecision: "candidate", reviewToken: "a".repeat(64) })) form.set(k, v);
      assert.ok((STORED_DEFAULT_REASONS as readonly string[]).includes(parseReviewForm(form).body.reason), action);
    }
    // The API's "This isn't me" reason, word for word.
    const api = readFileSync(join(WEB, "../api/src/marathon_api/routers/participant_gallery.py"), "utf8");
    assert.ok(api.includes(`NOT_ME_REASON = "${NOT_ME_REASON}"`));
    // The API returns history in id order (random ids); the page shows it newest first.
    const entries = [
      { id: "b", recordedAt: "2026-12-13T12:05:00Z" },
      { id: "a", recordedAt: "2026-12-13T13:40:00Z" },
      { id: "d", recordedAt: "2026-12-13T12:05:00Z" },
      { id: "c", recordedAt: "2026-12-13T14:00:00Z" },
    ];
    assert.deepEqual(historyNewestFirst(entries).map((e) => e.id), ["c", "a", "d", "b"]);
    assert.deepEqual(entries.map((e) => e.id), ["b", "a", "d", "c"], "the API's list is left as it was");
    assert.match(read("runners/[registrationId]/page.tsx"), /historyNewestFirst\(history\.items\)\.map/);
    assert.equal(historyTime("2026-12-13T13:40:00Z", "Asia/Karachi"), "13 Dec, 18:40");
    assert.equal(historyTime("2026-12-13T13:40:00Z", "Not/AZone"), "13 Dec, 13:40");
    assert.equal(historyTime("nonsense", "UTC"), "");
  });

  it("words counts, names and flash messages", () => {
    assert.equal(plural(1, "photo"), "1 photo");
    assert.equal(plural(3, "photo"), "3 photos");
    assert.equal(plural(1284, "runner"), "1,284 runners");
    assert.equal(runnerName({ displayName: "  " }), "Name not given");
    assert.equal(runnerName({ displayName: "Sample Runner" }), "Sample Runner");
    assert.equal(firstName(" Sample  Runner "), "Sample");
    assert.equal(firstName(null), null);
    assert.equal(firstName("   "), null);
    assert.equal(registrationNote("active"), null);
    assert.equal(registrationNote("withdrawn"), "Withdrawn");
    assert.equal(registrationNote("disputed"), "Disputed");
    assert.equal(foundByLabel("face"), "Found by face");
    assert.equal(foundByLabel("manual"), "Added by staff");
    assert.equal(foundByLabel("bib"), "Found by bib");
    assert.equal(reviewFlash({ notice: "match_approved" }, "Sample Runner").notice, "Approved. Sample Runner sees the photo once it is published.");
    assert.equal(reviewFlash({ notice: "match_rejected" }, "Sample Runner").notice, "Rejected. Sample Runner doesn’t see the photo.");
    assert.equal(reviewFlash({ notice: "match_approved" }, null).notice, NOTICES.match_approved);
    assert.equal(reviewFlash({ notice: "match_undone" }, "Sample Runner").notice, "Undone. The photo is back to how matching left it.");
    assert.equal(reviewFlash({ error: "review_conflict" }, null).error, ERRORS.review_conflict);
    assert.equal(reviewFlash({ notice: "<b>" }, "X").notice, null);
  });
});

describe("review choices and their messages (P6-027)", () => {
  it("has one message for every 409, and web codes for no single runner and the event's bib rules", () => {
    assert.equal(
      ERRORS.review_conflict,
      "That photo or its reading changed since the page loaded, or the reading is already approved for another runner. Refresh and try again.",
    );
    assert.equal(ERRORS.bib_no_runner, "No single active runner has that bib. Check the number, or the roster.");
    assert.equal(ERRORS.bib_rules, "That bib doesn’t follow this event’s bib rules.");
    assert.equal(errorCodeFor(new ApiError(409, "conflict"), "review_conflict"), "review_conflict");
    assert.equal(errorCodeFor(new FormError("x", "bib_no_runner")), "bib_no_runner");
    assert.equal(errorCodeFor(new FormError("x", "bib_rules")), "bib_rules");
    assert.equal(NOTICES.bib_corrected, "Bib fixed. The photo moves to the runner with that bib once its matches are re-checked, in a few minutes.");
  });

  it("maps each action to its message, 409 to one message and the correction's 422 to the bib rules", () => {
    const actions = read("actions.ts");
    assert.match(actions, /const REVIEWED = \{ approve: "match_approved", reject: "match_rejected", reset: "match_undone" \} as const;/);
    assert.equal(actions.match(/"review_conflict",\n  \);/g)?.length, 2);
    assert.doesNotMatch(actions, /"stale"/);
    assert.match(actions, /if \(active\.length !== 1\) throw new FormError\("no single active runner has that bib", "bib_no_runner"\);/);
    assert.match(actions, /error instanceof ApiError && error\.status === 422\) throw new FormError\("bib outside the event's rules", "bib_rules"\)/);
    // The group pages survive a review.
    for (const name of ["wpage", "page", "opage"]) assert.match(actions, new RegExp(`${name}: form\\.get\\("${name}"\\)`));
  });
});

describe("review pages (round 23)", () => {
  const list = read("page.tsx");
  const runner = read("runners/[registrationId]/page.tsx");
  const parts = read("ReviewParts.tsx");
  const css = read("review.css");

  it("keep the owner and admin gate", () => {
    for (const source of [list, runner]) assert.match(source, /requireEvent\(orgId, eventId, "review"\)/);
    assert.match(read("photo/[photoId]/[variant]/route.ts"), /requireEvent\(orgId, eventId, "review"\)/);
  });

  it("show where matching stands, the tabs, and the runner list in its own pane", () => {
    assert.match(list, /Photos waiting for you/);
    assert.match(list, /Runners don’t see them until you approve\./);
    assert.match(list, /Runners with matches/);
    assert.match(list, /Nothing is being re-checked\./);
    assert.match(list, /className="hm-rv-pane" role="region" aria-label="Runners on this page; scroll to see them all" tabIndex=\{0\}/);
    assert.match(css, /\.hm-rv-pane \{ max-height: 40rem;/);
    assert.match(list, /`Review \$\{runner\.waiting\.toLocaleString\("en-GB"\)\}`/);
    assert.match(list, /How photos reach runners/);
    assert.match(list, /A number read off a person/);
    assert.match(list, /That isn’t a bib number\. Use letters, numbers and dashes, as on the roster\./);
    assert.match(list, /Previews couldn’t load just now\. Refresh to see the photos before you decide\./);
    assert.match(parts, /Find a runner by bib number/);
  });

  it("group a runner's photos, with lime on the first Approve only and ink after", () => {
    for (const text of ["Waiting for you", "Matched to {first ?? \"this runner\"}", "Not shown to {first ?? \"this runner\"}", "What each choice does", "Open the large preview", "Add a note", "Fix the bib", "Save the bib", "Hide history", "not found on a person", "Face matches can’t be approved by hand.", "The photo isn’t published, so the runner can’t see it."]) {
      assert.ok(runner.includes(text), text);
    }
    assert.match(runner, /const lime = actions\.approve && !editing && !limeUsed;/);
    assert.match(runner, /\$\{lime \? "hm-btn--primary" : "hm-rv-ink"\}/);
    assert.equal(runner.match(/hm-btn--primary/g)?.length, 1);
    assert.match(runner, /\{first \? `Approve, this is \$\{first\}` : "Approve"\}/);
    assert.match(runner, /This runner is \{note\.toLowerCase\(\)\} on the roster, so their photos can’t be approved\. You can still reject them\./);
    // History opens one match through ?history=, from the API's history route.
    assert.match(runner, /`\/v1\/organizer\/events\/\$\{event\.id\}\/matches\/\$\{historyId\}\/history`/);
  });

  it("load photos only through the authorized proxies, with names and emails never in a URL", () => {
    for (const source of [list, runner]) {
      assert.doesNotMatch(source, /displayName[^\n]*(href|Href|URLSearchParams)|email/i);
      assert.match(source, /referrerPolicy="no-referrer"/);
    }
    assert.match(runner, /reviewPhotoHref\(org\.id, event\.id, photoId, "watermarked_preview"\)/);
    assert.match(runner, /target="_blank" rel="noopener noreferrer"/);
  });

  it("never ship the boards' sample people or numbers", () => {
    for (const source of [list, runner, parts]) {
      for (const sample of ["Ayesha", "Bilal", "Rivertown", "1,284", "1042", "62%", "Clear bib on her vest"]) assert.ok(!source.includes(sample), sample);
      assert.doesNotMatch(source, /\b(she|her)\b/);
    }
  });

  it("style only through hm- classes, with no transitions", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const split = (s: string) => s.split(/,(?![^(]*\))/).map((x) => x.trim());
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 50);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition|animation/);
    // 44px tap targets on phones.
    assert.match(plain, /@media \(max-width: 60rem\) \{[\s\S]*min-height: 44px; \}/);
  });
});

describe("match review API calls", () => {
  it("go through the real API client", async () => {
    const seen: string[] = [];
    const client = createApiClient({
      baseUrl: "https://api.example.invalid",
      fetchImpl: async (input) => {
        seen.push(input);
        return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
      },
    });
    await client.get(matchRunnersPath(EVENT), runnerListQuery("waiting", 2));
    await client.get(matchRunnersPath(EVENT), { registrationId: RUNNER, limit: "1" });
    await client.get(matchesPath(EVENT), { registrationId: RUNNER, limit: RUNNER_MATCH_BATCH, cursor: null });
    await client.get(`/v1/organizer/events/${EVENT}/matches/${MATCH}/history`);
    assert.deepEqual(seen, [
      `https://api.example.invalid/v1/organizer/events/${EVENT}/match-runners?waiting=true&limit=12&offset=12`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/match-runners?registrationId=${RUNNER}&limit=1`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/matches?registrationId=${RUNNER}&limit=100`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/matches/${MATCH}/history`,
    ]);
  });

  it("tell a page when a thumbnail request failed", async () => {
    const ok = watchFailures({ send: async <T>() => ({ items: [] }) as T });
    await ok.client.send("POST", "/v1/x");
    assert.equal(ok.failed(), false);
    const busy = watchFailures({ send: async () => { throw new ApiError(503, "busy"); } });
    await assert.rejects(busy.client.send("POST", "/v1/x"));
    assert.equal(busy.failed(), true);
  });

  it("never build a path with its own query string in the review pages", () => {
    const root = REVIEW;
    const files = readdirSync(root, { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f));
    let calls = 0;
    for (const file of files) {
      const source = readFileSync(join(root, file), "utf8");
      // Paths are a literal with id interpolations only (ids and the review action are validated
      // by the form parsers), or a path helper call.
      for (const found of source.matchAll(/client\s*[?!]?\.\s*(?:get|send|getBinary)\b(?:<[^>()]*>)?\(\s*(?:"[A-Z]+",\s*)?([^,)]*\)?)/g)) {
        calls += 1;
        const path = found[1]!.trim();
        assert.ok(!path.includes("?"), `${file}: ${path}`);
        if (path.startsWith("`")) {
          for (const part of path.matchAll(/\$\{([^}]*)\}/g)) assert.match(part[1]!, /^(?:[a-z][A-Za-z]*Id|[a-z][A-Za-z]*\.(?:id|[a-z][A-Za-z]*Id|action)|api)$/, `${file}: ${path}`);
        } else {
          assert.match(path, /^(?:matchRunnersPath|matchesPath|registrationByBibPath|variantUrlPath)\(/, `${file}: ${path}`);
        }
      }
    }
    assert.ok(calls >= 6);
  });
});
