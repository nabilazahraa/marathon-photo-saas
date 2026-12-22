import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

// P6-046: "Find your event" sits in the middle of the paper band between the hero's ribbon and the
// steps' ribbon (request of 22 December 2026). Before, it had 40 px above and 144 px below.
const css = readFileSync(new URL("../src/app/home.css", import.meta.url), "utf8");
const page = readFileSync(new URL("../src/app/page.tsx", import.meta.url), "utf8");

/** The declarations of the first rule whose selector list is exactly `selector`. */
function rule(selector: string): string {
  const at = css.indexOf(`\n${selector} {`);
  assert.ok(at >= 0, selector);
  return css.slice(at, css.indexOf("}", at));
}

describe("homepage events band spacing (P6-046)", () => {
  it("has the same space above the heading as below the cards", () => {
    // One padding value on both sides: half of the old top (space-xl) plus the old bottom (section-gap).
    assert.match(rule(".hm-events"), /padding-block: calc\(\(var\(--space-xl\) \+ var\(--section-gap\)\) \/ 2\);?\s*$/);
    assert.doesNotMatch(rule(".hm-events"), /padding-top|padding-bottom|margin/);
    // Nothing else adds space on one side only: the steps band starts straight after it,
    assert.doesNotMatch(rule(".hm-steps"), /margin/);
    // and both ribbons sit inside their own ink sections, at the edges that touch this band.
    assert.match(rule(".hm-hero__ribbon"), /position: absolute;[^}]*bottom: 0/);
    assert.match(rule(".hm-steps::before"), /position: absolute;[^}]*top: 0;[^}]*background: var\(--checker\)/);
  });

  it("keeps the events band between the hero and the steps", () => {
    const hero = page.indexOf('className="hm-ribbon hm-hero__ribbon"');
    const events = page.indexOf('<section className="hm-events" id="events"');
    const steps = page.indexOf('<section className="hm-steps hm-on-ink"');
    assert.ok(hero > 0 && hero < events && events < steps);
    // No other section sits between the events band and the steps.
    assert.equal(page.slice(events, steps).match(/<section /g)?.length, 1);
  });
});
