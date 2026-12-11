import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ERRORS, NOTICES } from "../src/lib/notices.ts";
import {
  MAX_ROSTER_SEARCH,
  importImpact,
  importWarning,
  impactToken,
  rosterPath,
  rosterSearch,
} from "../src/lib/roster.ts";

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

  const SAMPLE = "0123456789abcdef".repeat(2); // a dummy impact value
  const FULL = { newCount: 2, updateCount: 3, emailChangeCount: 1, signInEndCount: 0, tooManyChanges: false, impact: SAMPLE };

  it("shows import counts only when the API gives all of them and a valid token", () => {
    assert.deepEqual(importImpact(FULL), {
      added: 2,
      updated: 3,
      emailChanges: 1,
      signInEnds: 0,
      tooManyChanges: false,
      token: SAMPLE,
    });
    assert.equal(importImpact({}), null);
    assert.equal(importImpact({ ...FULL, updateCount: null }), null);
    assert.equal(importImpact({ ...FULL, impact: null }), null);
    assert.equal(importImpact({ ...FULL, impact: "../x" }), null);
    assert.equal(importImpact({ ...FULL, tooManyChanges: true })?.tooManyChanges, true);
  });

  it("accepts only a well-formed impact token from the commit form", () => {
    assert.equal(impactToken(SAMPLE), SAMPLE);
    for (const value of [null, "", "ABCDEF0123456789abcdef0123456789", `${SAMPLE}0`, "x&impact=y", 5]) {
      assert.equal(impactToken(value), null);
    }
  });

  it("warns before an import that signs runners out, naming both effects", () => {
    const both = importWarning({ emailChanges: 2, signInEnds: 1 });
    assert.match(both, /2 runners' emails change/);
    assert.match(both, /enrolled face are cleared/);
    assert.match(both, /1 active runner is withdrawn/);
    assert.doesNotMatch(importWarning({ emailChanges: 0, signInEnds: 3 }), /email/);
    assert.match(importWarning({ emailChanges: 1, signInEnds: 0 }), /1 runner's email changes/);
  });

  it("uses fixed messages that echo no bib or address", () => {
    for (const message of [NOTICES.runner_added, NOTICES.committed, ERRORS.bib_taken, ERRORS.import_conflict]) {
      assert.ok(!/@|\d/.test(message), message);
    }
    assert.match(ERRORS.bib_taken, /already on the roster/);
  });
});
