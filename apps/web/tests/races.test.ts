import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { STAGGER_GAP, courseOf } from "../src/lib/event-overview.ts";
import {
  CODE_BAD,
  CODE_TAKEN,
  checkpointRows,
  codeProblem,
  metresReadback,
  nextSortOrder,
  raceFacts,
  racesSummary,
} from "../src/lib/races.ts";
import type { Checkpoint, Race } from "../src/lib/types.ts";

// P6-022: the races and checkpoints page rebuilt from the approved round 18 boards
// (StaffEventRaces-pj22, StaffEventRacesEdit-0thn, StaffEventRacesStates-ed5i). Same read, role
// gate, server actions and form fields; new checkpoints now go at the end of the race's list.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const page = read(`${DIR}/races/page.tsx`);
const blocks = read(`${DIR}/races/RaceBlocks.tsx`);
const css = read(`${DIR}/races/races.css`);
const actions = read(`${DIR}/actions.ts`);
const squash = (s: string) => s.replace(/\s+/g, " ");

let seq = 0;
const cp = (name: string, distanceM: number | null, status = "active", sortOrder = seq): Checkpoint => ({
  id: `00000000-0000-4000-8000-${String(++seq).padStart(12, "0")}`,
  raceId: "r",
  name,
  distanceM,
  sortOrder,
  status,
});
const race = (name: string, distanceM: number | null, checkpoints: Checkpoint[], status = "active", code = name.toLowerCase().replace(/\s+/g, "-")): Race => ({
  id: `10000000-0000-4000-8000-${String(++seq).padStart(12, "0")}`,
  code,
  name,
  distanceM,
  sortOrder: 0,
  status,
  checkpoints,
});

describe("races helpers (P6-022)", () => {
  it("puts a new checkpoint after every stored one, archived ones included", () => {
    assert.equal(nextSortOrder([]), 0);
    assert.equal(nextSortOrder([{ sortOrder: 0 }, { sortOrder: 0 }]), 1);
    assert.equal(nextSortOrder([{ sortOrder: 3 }, { sortOrder: 7 }, { sortOrder: -2 }]), 8);
    assert.equal(nextSortOrder([cp("Old gate", 500, "archived", 12), cp("Start", 0, "active", 4)]), 13);
    // At the API's limit the number repeats; equal numbers sort by creation, so it is still last.
    assert.equal(nextSortOrder([{ sortOrder: 10_000 }]), 10_000);
    assert.equal(nextSortOrder([{ sortOrder: -20_000 }]), -10_000);
  });

  it("reads the gaps off the table: start, plus distances, red only past the finish or out of order", () => {
    const rows = checkpointRows(race("10K", 10_000, [cp("Start", 0), cp("Bridge", 5000), cp("Old gate", 6000, "archived"), cp("Water", 5400), cp("Back", 4000), cp("Park", 12_000), cp("Tent", null)]));
    assert.deepEqual(rows.map((r) => [r.position, r.at, r.gap, r.warn, r.archived]), [
      [1, "0 km", "Start", false, false],
      [2, "5 km", "+5 km", false, false],
      [3, "6 km", "", false, true],
      [4, "5.4 km", "+0.4 km", false, false],
      [5, "4 km", "Before the one above", true, false],
      [6, "12 km", "Past the 10 km finish", true, false],
      [7, "Not set", "Not set", false, false],
    ]);
    assert.equal(checkpointRows(race("Late", 5000, [cp("Gate", 1500)]))[0]!.gap, "1.5 km in");
    // With no race distance nothing is past the finish.
    assert.equal(checkpointRows(race("Open", null, [cp("A", 0), cp("B", 90_000)]))[1]!.warn, false);
  });

  it("keeps the API's order and the stored sort number for editing", () => {
    const rows = checkpointRows(race("R", 1000, [cp("B", 600, "active", 5), cp("A", 100, "active", 2)]));
    assert.deepEqual(rows.map((r) => [r.name, r.sortOrder]), [["B", 5], ["A", 2]]);
  });

  it("states the race head facts", () => {
    assert.deepEqual(raceFacts(race("Half", 21_097, [cp("S", 0), cp("Old", 9, "archived")])), { distance: "21.1 km", checkpoints: "1 active, 1 archived" });
    assert.deepEqual(raceFacts(race("Fun", null, [])), { distance: "Not set", checkpoints: "None" });
    assert.deepEqual(raceFacts(race("Ten", 10_000, [cp("S", 0), cp("F", 10_000)])), { distance: "10 km", checkpoints: "2 active" });
  });

  it("counts active races and checkpoints and lists what is not filled in yet", () => {
    const summary = racesSummary([
      race("Half", 21_097, [cp("S", 0), cp("F", 21_097), cp("Old", 5, "archived")]),
      race("Fun run", null, []),
      race("Walk", 3000, [cp("Gone", 0, "archived")]),
      race("Kids", null, [cp("S", 0)], "archived"),
    ]);
    assert.equal(summary.races, 3);
    assert.equal(summary.activeCheckpoints, 2);
    assert.equal(summary.archivedRaces, 1);
    assert.deepEqual(summary.fixes.map((f) => [f.text, f.action]), [
      ["Fun run has no distance", "Set it"],
      ["Fun run has no checkpoints", "Add one"],
      ["Walk has no active checkpoints", "Add one"],
    ]);
    assert.deepEqual(racesSummary([race("Ten", 10_000, [cp("S", 0)])]).fixes, []);
  });

  it("checks the short code as it is typed, in our wording, ignoring case for clashes", () => {
    assert.equal(codeProblem("", ["10k"]), null);
    assert.equal(codeProblem("half-marathon", ["10k"]), null);
    assert.equal(codeProblem("Half Marathon", ["10k"]), CODE_BAD);
    assert.equal(codeProblem("a--b", []), CODE_BAD);
    assert.equal(codeProblem("-a", []), CODE_BAD);
    assert.equal(codeProblem("10k", ["10K"]), CODE_TAKEN);
    assert.equal(CODE_BAD, "Use lowercase letters, digits and single hyphens, for example half-marathon.");
    assert.equal(CODE_TAKEN, "Already used by a race in this event.");
  });

  it("reads metres back as km", () => {
    assert.equal(metresReadback("21097"), "21.1 km");
    assert.equal(metresReadback(" 10500 "), "10.5 km");
    assert.equal(metresReadback("0"), "0 km");
    assert.equal(metresReadback(""), null);
    assert.equal(metresReadback("1.5"), null);
    assert.equal(metresReadback("-3"), null);
  });

  it("puts course labels on two rows when checkpoints sit close (courseOf, shared with the overview)", () => {
    assert.equal(STAGGER_GAP, 12);
    const close = courseOf(race("10K", 10_000, [cp("Start", 0), cp("Bridge", 5000), cp("Water", 5400), cp("Finish", 10_000)]));
    assert.equal(close.stagger, true);
    assert.equal(close.even, false);
    const apart = courseOf(race("Half", 21_097, [cp("Start", 0), cp("Bridge", 5000), cp("Road", 10_500), cp("Finish", 21_097)]));
    assert.equal(apart.stagger, false);
    // Archived checkpoints are left off the course.
    assert.deepEqual(courseOf(race("R", 1000, [cp("A", 0), cp("Gone", 500, "archived"), cp("B", 1000)])).marks.map((m) => m.name), ["A", "B"]);
  });
});

describe("races page wiring (P6-022 keeps P6-008)", () => {
  it("loads the races once and gates every change on the manage role", () => {
    assert.match(page, /const \{ client, org, event \} = await requireEvent\(orgId, eventId\);/);
    assert.match(page, /const races = await load\(client\.get<Page<Race>>\(`\/v1\/organizer\/events\/\$\{event\.id\}\/races`\)\);/);
    assert.equal((page.match(/client\.get</g) ?? []).length, 1);
    assert.match(page, /const canManage = roleAllows\(org\.role, "manage"\);/);
    assert.match(page, /import \{ createCheckpoint, createRace, updateCheckpoint, updateRace \} from "\.\.\/actions\.ts";/);
    assert.match(squash(page), /\{canManage \? \( <AddRaceForm/);
    assert.match(squash(page), /\{canManage \? \( <a className="hm-btn hm-btn--secondary hm-btn--small" href="#add-race">/);
  });

  it("keeps the server actions' form fields", () => {
    for (const field of ['name="organizationId"', 'name="eventId"', 'name="raceId"', 'name="checkpointId"', 'name="name"', 'name="code"', 'name="sortOrder"', 'name="status"']) {
      assert.ok(blocks.includes(field), field);
    }
    assert.ok(blocks.includes("name={name}"));
    assert.equal((blocks.match(/name="distanceM"/g) ?? []).length, 4);
    assert.match(blocks, /pattern=\{CODE_PATTERN\}/);
  });

  it("saves new checkpoints at the end of the race's list, read fresh in the action", () => {
    assert.match(squash(actions), /const races = await client\.get<Page<Race>>\(`\$\{s\.api\}\/races`\); const race = races\.items\.find\(\(item\) => item\.id === raceId\); const body = \{ name, distanceM, sortOrder: nextSortOrder\(race\?\.checkpoints \?\? \[\]\) \};/);
    assert.ok(!/optionalInteger\(form, "sortOrder", -10_000, 10_000\) \?\? 0,\s*\};\s*await \(await staffClient\(\)\)\.send\("POST", `\$\{s\.api\}\/races\/\$\{raceId\}\/checkpoints`/.test(actions));
  });

  it("opens rows and races to edit in the page, asks in a box before archiving a race, and never uses browser prompts", () => {
    assert.match(blocks, /^"use client";/);
    assert.ok(!/window\.(confirm|prompt|alert)|\bconfirm\(/.test(blocks + page));
    assert.match(squash(blocks), /\{archiving \? \( <ConfirmDialog label="Save race" title=\{`Archive \$\{race\.name\}\?`\}/);
    assert.match(blocks, /const archiving = race\.status === "active" && status === "archived";/);
    // A save or refused change re-renders the page, which remounts the blocks and closes the forms.
    assert.match(page, /key=\{`\$\{race\.id\}-\$\{rendered\}`\}/);
  });

  it("uses only hm- selectors, no transitions or animation, and 44px targets on phones", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)]
      .flatMap((m) => m[1]!.split(/,(?![^(]*\))/).map((x) => x.trim()))
      .filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 50);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.ok(!/animation|transition:(?!\s*none)/.test(plain));
    assert.ok(!/letter-spacing:(?!\s*0)/.test(plain), "no tracked capitals");
    assert.match(plain, /\.hm \.hm-races-plain, \.hm \.hm-races-plain\.hm-races-plain--row, \.hm \.hm-races \.hm-btn \{ min-height: 44px; \}/);
  });

  it("has one lime button: Add race", () => {
    assert.equal(((blocks + page).match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(blocks, /<button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Add race<\/button>/);
  });
});

const ORG = "11111111-1111-4111-8111-111111111111";
const EVENT = "aaaaaaaa-0000-4000-8000-000000000001";

function render(component: string, props: Record<string, unknown>): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import * as blocks from "./src/app/dashboard/o/[orgId]/events/[eventId]/races/RaceBlocks.tsx";
    const props = JSON.parse(process.argv[1]);
    const actions = { updateRace: "/update-race", createCheckpoint: "/create-cp", updateCheckpoint: "/update-cp" };
    process.stdout.write(renderToStaticMarkup(createElement(blocks[${JSON.stringify(component)}], { actions, action: "/create-race", ...props })));
  `, JSON.stringify(props)], { cwd: WEB, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("race blocks render (P6-022)", () => {
  const half = race("Half marathon", 21_097, [cp("Start line", 0), cp("First bridge", 5000), cp("Old gate", 18_500, "archived"), cp("Finish line", 21_097)], "active", "half");

  it("draws the race head, the course without archived checkpoints, and the table", () => {
    const html = render("RaceSection", { race: half, position: 1, organizationId: ORG, eventId: EVENT, canManage: true });
    assert.match(html, /<h2 id="race-[^"]+-title">Half marathon<\/h2>/);
    assert.match(html, /<dt>Code<\/dt><dd><span class="hm-races-code">half<\/span><\/dd>/);
    assert.match(html, /<dt>Distance<\/dt><dd>21\.1 km<\/dd>/);
    assert.match(html, /<dt>Checkpoints<\/dt><dd>3 active, 1 archived<\/dd>/);
    assert.match(html, /<ol class="hm-races-scale" aria-label="Checkpoints along the Half marathon course">/);
    assert.equal((html.match(/--at:/g) ?? []).length, 3);
    assert.match(html, /<tr class="is-archived">.*?<span class="hm-races-cpname">Old gate<\/span><span class="hm-races-tag">Archived<\/span>/);
    assert.match(html, /Edit race<span class="visually-hidden"> Half marathon<\/span>/);
    assert.equal((html.match(/>Edit<span class="visually-hidden">/g) ?? []).length, 4);
    assert.match(html, /<summary>.*Add a checkpoint<span class="visually-hidden"> to Half marathon<\/span><\/summary>/);
    assert.match(html, /<form class="hm-races-frow hm-races-frow--add" action="\/create-cp">/);
    assert.match(html, /Added at the end of the list\. Change its sort number to move it\./);
    // The stored sort number shows only while editing.
    assert.ok(!html.includes("Sort number"));
    assert.ok(!html.includes('name="sortOrder"'));
  });

  it("shows the view-only role no edit, no adding and no actions column", () => {
    const html = render("RaceSection", { race: half, position: 1, organizationId: ORG, eventId: EVENT, canManage: false });
    assert.ok(!html.includes("Edit"));
    assert.ok(!html.includes("Add a checkpoint"));
    assert.ok(!html.includes("Actions"));
    assert.ok(!html.includes("<form"));
    const empty = render("RaceSection", { race: race("Fun run", null, []), position: 3, organizationId: ORG, eventId: EVENT, canManage: false });
    assert.match(empty, /<p class="hm-races-none">No checkpoints yet\.<\/p>/);
  });

  it("asks a manager for the places along an empty course, and says when every checkpoint is archived", () => {
    const empty = render("RaceSection", { race: race("Fun run", null, []), position: 3, organizationId: ORG, eventId: EVENT, canManage: true });
    assert.match(empty, /No checkpoints yet\. Add the places along the course where photos are taken\./);
    assert.match(empty, /<dt>Distance<\/dt><dd>Not set<\/dd>/);
    assert.match(empty, /<dt>Checkpoints<\/dt><dd>None<\/dd>/);
    const gone = render("RaceSection", { race: race("Walk", 3000, [cp("Gate", 0, "archived")]), position: 2, organizationId: ORG, eventId: EVENT, canManage: true });
    assert.match(gone, /Every checkpoint is archived\./);
  });

  it("opens an archived race with its edit form, the stored sort number and no adding", () => {
    const kids = race("Kids dash", 1000, [cp("Start line", 0)], "archived", "kids");
    const html = render("RaceSection", { race: kids, position: 4, organizationId: ORG, eventId: EVENT, canManage: true, heading: "h3", startEditing: true });
    assert.match(html, /<section class="hm-races-race hm-races-race--archived"/);
    assert.match(html, /<h3 id="race-[^"]+-title">Kids dash<\/h3>/);
    assert.match(html, /<h3 id="[^"]+">Edit Kids dash<\/h3>/);
    assert.match(html, /Code <span class="hm-races-code">kids<\/span> is fixed: the roster uses it/);
    assert.match(html, /<label for="[^"]+">Sort number<\/label><input [^>]*name="sortOrder"[^>]*value="0"/);
    assert.match(html, /Lower first/);
    assert.match(html, /Archived: no new checkpoints, and roster rows with its code are refused/);
    assert.match(html, /<span class="hm-races-readout" id="[^"]+">1 km<\/span>/);
    assert.match(html, /Archived races take no new checkpoints, and a roster import refuses rows with code kids\. Set the race to Active to change that\./);
    assert.ok(!html.includes("Add a checkpoint"));
  });

  it("folds archived races into one list with their summary", () => {
    const kids = race("Kids dash", 1000, [cp("Start line", 0), cp("Finish line", 1000)], "archived", "kids");
    const html = render("ArchivedRaces", { races: [kids], firstPosition: 4, organizationId: ORG, eventId: EVENT, canManage: true });
    assert.match(html, /<h2 id="archived-races-title">Archived races<\/h2>/);
    assert.match(html, /<strong>Kids dash<\/strong><span class="hm-races-code">kids<\/span>/);
    assert.match(html, /1 km, 2 checkpoints/);
    assert.match(html, /aria-expanded="false"/);
    assert.ok(!render("ArchivedRaces", { races: [kids], firstPosition: 4, organizationId: ORG, eventId: EVENT, canManage: false }).includes("<button"));
  });

  it("adds a race with the code rule, the km hint and the lime submit", () => {
    const html = render("AddRaceForm", { organizationId: ORG, eventId: EVENT, codes: ["half"] });
    assert.match(html, /<h2 id="add-race-title">Add a race<\/h2>/);
    assert.match(html, /Add each distance runners can enter\. Checkpoints come after, on the race\./);
    assert.match(html, /<form action="\/create-race">/);
    assert.match(html, /Lowercase letters, digits and hyphens\./);
    assert.match(html, /For example 10000 for a 10K/);
    assert.match(html, /The short code cannot be changed later\. Your roster CSV uses it: race_category must match the code of an active race, in any case\./);
    assert.match(html, /pattern="\[a-z0-9\]\+\(-\[a-z0-9\]\+\)\*"/);
  });
});
