import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ERRORS, NOTICES } from "../src/lib/notices.ts";
import { MAX_ROSTER_SEARCH, importImpact, rosterPath, rosterSearch } from "../src/lib/roster.ts";

const BASE = "/dashboard/o/org/events/event";
const CURSOR = "14000000-0000-4000-8000-0000000000AB";

describe("roster editing (P4-009)", () => {
  it("keeps a trimmed search and drops blank or oversized ones", () => {
    assert.equal(rosterSearch("  Runner 9 "), "Runner 9");
    for (const value of [undefined, null, "", "   ", ["a"], "x".repeat(MAX_ROSTER_SEARCH + 1)]) {
      assert.equal(rosterSearch(value), undefined);
    }
    assert.equal(rosterSearch("x".repeat(MAX_ROSTER_SEARCH)), "x".repeat(MAX_ROSTER_SEARCH));
  });

  it("builds roster links that keep the search and page, encoded", () => {
    assert.equal(rosterPath(BASE), `${BASE}/roster`);
    assert.equal(rosterPath(BASE, { q: "a&b=c #x" }), `${BASE}/roster?q=a%26b%3Dc+%23x`);
    assert.equal(
      rosterPath(BASE, { q: "9017", cursor: CURSOR }),
      `${BASE}/roster?q=9017&cursor=${CURSOR.toLowerCase()}`,
    );
    // Only a canonical id is kept as the cursor; anything else is dropped.
    assert.equal(rosterPath(BASE, { cursor: "../../admin" }), `${BASE}/roster`);
    assert.equal(rosterPath(BASE, { cursor: null, q: "" }), `${BASE}/roster`);
  });

  it("shows import counts only when the API gives all three", () => {
    assert.deepEqual(importImpact({ newCount: 2, updateCount: 3, emailChangeCount: 1 }), {
      added: 2,
      updated: 3,
      emailChanges: 1,
    });
    assert.equal(importImpact({}), null);
    assert.equal(importImpact({ newCount: 1, updateCount: null, emailChangeCount: 0 }), null);
  });

  it("uses fixed messages that echo no bib or address", () => {
    for (const message of [NOTICES.runner_added, NOTICES.committed, ERRORS.bib_taken, ERRORS.import_conflict]) {
      assert.ok(!/@|\d/.test(message), message);
    }
    assert.match(ERRORS.bib_taken, /already on the roster/);
  });
});
