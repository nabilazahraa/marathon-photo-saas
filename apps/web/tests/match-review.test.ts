import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { createApiClient } from "../src/lib/api-client.ts";
import {
  MAX_RUNNER_PAGE,
  RUNNER_PAGE_SIZE,
  matchRunnersPath,
  matchState,
  parsePage,
  parseRunnerView,
  plural,
  registrationNote,
  runnerHref,
  runnerListHref,
  runnerListQuery,
  runnerName,
  runnerReturnPath,
  waitingFirst,
} from "../src/lib/match-review.ts";
import { matchesPath } from "../src/lib/photo-library.ts";

const ORG = "10000000-0000-4000-8000-000000000001";
const EVENT = "20000000-0000-4000-8000-000000000001";
const RUNNER = "30000000-0000-4000-8000-000000000001";
const MATCH = "40000000-0000-4000-8000-000000000001";
const CURSOR = "50000000-0000-4000-8000-000000000001";
const base = `/dashboard/o/${ORG}/events/${EVENT}/review`;

const match = (overrides: Partial<Parameters<typeof matchState>[0]> = {}) => ({
  decision: "candidate" as const,
  reviewedAt: null,
  isActive: true,
  outdated: false,
  shownWithoutReview: false,
  sourceKind: "bib" as const,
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
    assert.equal(runnerListHref(base, "waiting"), base);
    assert.equal(runnerListHref(base, "all", 2), `${base}?view=all&page=2`);
    assert.equal(runnerHref(base, RUNNER), `${base}/runners/${RUNNER}`);
    assert.equal(
      runnerHref(base, RUNNER, { view: "all", cursor: CURSOR, correct: MATCH, anchor: `match-${MATCH}` }),
      `${base}/runners/${RUNNER}?view=all&cursor=${CURSOR}&correct=${MATCH}#match-${MATCH}`,
    );
  });

  it("returns review actions to the runner's photos, or to the list", () => {
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: CURSOR, matchId: MATCH, view: "all" }),
      `${base}/runners/${RUNNER}?view=all&cursor=${CURSOR}#match-${MATCH}`,
    );
    assert.equal(runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: null, matchId: null, view: null }), `${base}/runners/${RUNNER}`);
    assert.equal(runnerReturnPath(ORG, EVENT, { runner: null, cursor: CURSOR, matchId: MATCH, view: "all" }), `${base}?view=all`);
    // Nothing that is not a UUID reaches the redirect.
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: "https://evil.example", cursor: "x?y", matchId: "a#b", view: "<x>" }),
      base,
    );
    assert.equal(
      runnerReturnPath(ORG, EVENT, { runner: RUNNER, cursor: "../x", matchId: "x#y", view: "all" }),
      `${base}/runners/${RUNNER}?view=all`,
    );
  });
});

describe("match state in plain words", () => {
  it("names every state the API can report", () => {
    assert.equal(matchState(match()).key, "waiting");
    assert.equal(matchState(match()).label, "Waiting for you");
    assert.equal(matchState(match({ shownWithoutReview: true })).label, "Shown to runner");
    assert.match(matchState(match({ shownWithoutReview: true, sourceKind: "face" })).hint, /face/);
    assert.equal(matchState(match({ decision: "approved", reviewedAt: "2026-12-14T10:00:00Z" })).label, "Approved");
    assert.equal(matchState(match({ decision: "rejected", reviewedAt: "2026-12-14T10:00:00Z" })).label, "Rejected");
    assert.equal(matchState(match({ decision: "rejected", reviewedAt: null })).label, "Hidden by runner");
    assert.equal(matchState(match({ outdated: true })).key, "outdated");
    assert.equal(matchState(match({ isActive: false })).key, "outdated");
    // An outdated match is never "waiting": only current candidates wait for staff.
    assert.notEqual(matchState(match({ outdated: true })).key, "waiting");
  });

  it("puts waiting photos first and keeps the API order otherwise", () => {
    const items = [
      { ...match({ shownWithoutReview: true }), id: "a" },
      { ...match(), id: "b" },
      { ...match({ decision: "rejected", reviewedAt: "t" }), id: "c" },
      { ...match(), id: "d" },
    ];
    assert.deepEqual(waitingFirst(items).map((m) => m.id), ["b", "d", "a", "c"]);
  });

  it("words counts and names", () => {
    assert.equal(plural(1, "photo"), "1 photo");
    assert.equal(plural(3, "photo"), "3 photos");
    assert.equal(plural(2, "runner"), "2 runners");
    assert.equal(runnerName({ displayName: "  " }), "Name not given");
    assert.equal(runnerName({ displayName: "Ayesha Khan" }), "Ayesha Khan");
    assert.equal(registrationNote("active"), null);
    assert.equal(registrationNote("withdrawn"), "Withdrawn");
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
    await client.get(matchesPath(EVENT), { registrationId: RUNNER, limit: 12, cursor: null });
    assert.deepEqual(seen, [
      `https://api.example.invalid/v1/organizer/events/${EVENT}/match-runners?waiting=true&limit=12&offset=12`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/match-runners?registrationId=${RUNNER}&limit=1`,
      `https://api.example.invalid/v1/organizer/events/${EVENT}/matches?registrationId=${RUNNER}&limit=12`,
    ]);
  });

  it("never build a path with its own query string in the review pages", () => {
    const root = fileURLToPath(new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/review/", import.meta.url));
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
          assert.match(path, /^(?:matchRunnersPath|matchesPath|registrationByBibPath|thumbnailPath|variantUrlPath)\(/, `${file}: ${path}`);
        }
      }
    }
    assert.ok(calls >= 5);
  });
});
