import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { ERRORS, NOTICES } from "../src/lib/notices.ts";
import {
  ROSTER_PROBLEMS,
  activeRaceCodes,
  count,
  groupProblems,
  importStage,
  importSteps,
  importWarning,
  importWarningParts,
  isFileProblem,
  orList,
  pageLine,
  problemWording,
  raceRule,
  rosterPath,
  rowsText,
  runnerTag,
  upToDate,
} from "../src/lib/roster.ts";

// P6-023: the roster rebuilt from the approved round 19 boards (StaffEventRoster*). The import
// (check, then import or discard), adding a runner, the email correction, clearing an enrolled face,
// the search and the paging keep their actions and checks; the page shows only what the API returns.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const ROOT = join(WEB, "..", "..");
const read = (path: string) => readFileSync(join(WEB, path), "utf8").replace(/\r\n/g, "\n");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]";
const page = read(`${DIR}/roster/page.tsx`);
const css = read(`${DIR}/roster/roster.css`);
const actions = read(`${DIR}/actions.ts`);
const dialog = read("src/components/ConfirmDialog.tsx");
const squash = (s: string) => s.replace(/\s+/g, " ");
const BASE = "/dashboard/o/org/events/event";
const ID = "14000000-0000-4000-8000-0000000000ab";
const ID2 = "14000000-0000-4000-8000-0000000000cd";

describe("roster import stages and steps (P6-023)", () => {
  it("reads where an import stands, a discarded file included", () => {
    assert.equal(importStage(null), "choose");
    assert.equal(importStage({ status: "uploaded", rejectedCount: 0, errors: [] }), "check");
    assert.equal(importStage({ status: "completed", rejectedCount: 0, errors: [] }), "imported");
    // The API marks a discarded file failed, with no problems.
    assert.equal(importStage({ status: "failed", rejectedCount: 0, errors: [] }), "discarded");
    assert.equal(importStage({ status: "failed", rejectedCount: 2, errors: [] }), "failed");
    assert.equal(importStage({ status: "failed", rejectedCount: 1, errors: [{ codes: ["email.invalid"] }] }), "failed");
    assert.equal(
      importStage({ status: "failed", rejectedCount: 0, errors: [{ codes: ["file.encoding", "file.missing_column"] }] }),
      "unreadable",
    );
    assert.equal(importStage({ status: "failed", rejectedCount: 1, errors: [{ codes: ["file.empty", "row.malformed"] }] }), "failed");
    assert.equal(importStage({ status: "something_new", rejectedCount: 0, errors: [] }), "choose");
  });

  it("marks the three steps for every stage", () => {
    assert.deepEqual(importSteps("choose"), ["now", "next", "next"]);
    assert.deepEqual(importSteps("check"), ["done", "done", "now"]);
    assert.deepEqual(importSteps("failed"), ["done", "bad", "next"]);
    assert.deepEqual(importSteps("unreadable"), ["done", "bad", "next"]);
    assert.deepEqual(importSteps("imported"), ["done", "done", "done"]);
    assert.deepEqual(importSteps("discarded"), ["done", "done", "off"]);
  });

  it("counts rows already up to date only when the API's counts allow it", () => {
    assert.equal(upToDate(1330, { added: 1240, updated: 86 }), 4);
    assert.equal(upToDate(10, { added: 10, updated: 0 }), 0);
    assert.equal(upToDate(5, { added: 4, updated: 3 }), null);
  });

  it("lists each consequence of a risky import, and the old one-line warning still reads the same", () => {
    assert.deepEqual(importWarningParts({ emailChanges: 0, signInEnds: 0 }), []);
    const parts = importWarningParts({ emailChanges: 3, signInEnds: 2 });
    assert.equal(parts.length, 2);
    assert.match(parts[0] ?? "", /^3 runners' emails change: each is signed out/);
    assert.match(parts[1] ?? "", /^2 active runners are withdrawn/);
    assert.equal(importWarning({ emailChanges: 3, signInEnds: 2 }), `Import this file? ${parts.join(" ")}`);
  });
});

describe("roster problem wording (P6-023)", () => {
  it("words every problem code the API reports", () => {
    const api = [
      readFileSync(join(ROOT, "apps/api/src/marathon_api/roster.py"), "utf8"),
      readFileSync(join(ROOT, "apps/api/src/marathon_api/routers/roster.py"), "utf8"),
    ].join("\n");
    const codes = new Set([...api.matchAll(/"((?:file|row|event_id|bib_number|email|status|display_name|race_category)\.[a-z_]+)"/g)].map((m) => m[1]));
    assert.ok(codes.size >= 20, `found ${codes.size} codes`);
    for (const code of codes) assert.ok(Object.hasOwn(ROSTER_PROBLEMS, code as string), `no wording for ${code}`);
  });

  it("shows a code it does not know as itself, with a general fix", () => {
    assert.deepEqual(problemWording("email.brand_new"), {
      problem: "email.brand_new",
      fix: "Check this against What the file needs.",
      known: false,
    });
    assert.deepEqual(problemWording("toString"), {
      problem: "toString",
      fix: "Check this against What the file needs.",
      known: false,
    });
    assert.equal(problemWording("email.invalid").problem, "Email is not a valid address");
    assert.equal(problemWording("email.invalid").known, true);
  });

  it("names the event's active race codes in the race fix and the file guide", () => {
    assert.equal(
      problemWording("race_category.unknown", ["half", "10k", "fun-run"]).fix,
      "Use one of the active race codes (half, 10k or fun-run), in any case, or leave race_category blank.",
    );
    assert.equal(problemWording("race_category.unknown", null).fix, "Use an active race code, or leave it blank.");
    assert.equal(problemWording("race_category.unknown", []).fix, "Use an active race code, or leave it blank.");
    assert.match(raceRule(["half", "10k"]), /one of their codes, in any case: half or 10k\.$/);
    assert.match(raceRule([]), /Any text while the event has no active races\./);
    assert.match(raceRule(null), /one of their codes, in any case\.$/);
    const race = (code: string, status: string) => ({ code, status });
    assert.deepEqual(activeRaceCodes({ items: [race("half", "active"), race("old", "archived")], nextCursor: null }), ["half"]);
    assert.equal(activeRaceCodes({ items: [race("half", "active")], nextCursor: "x" }), null);
    assert.equal(activeRaceCodes(null), null);
  });

  it("groups the rows by problem, the most common first, rows capped with 'and N more'", () => {
    const groups = groupProblems([
      { rowNumber: 51, codes: ["race_category.unknown"] },
      { rowNumber: 14, codes: ["email.duplicate_in_file"] },
      { rowNumber: 52, codes: ["race_category.unknown", "status.invalid"] },
      { rowNumber: 53, codes: ["race_category.unknown"] },
      { rowNumber: 60, codes: ["race_category.unknown"] },
      { rowNumber: 215, codes: ["email.duplicate_in_file"] },
      { rowNumber: 7, codes: ["mystery.code"] },
    ]);
    assert.deepEqual(groups.map((g) => g.code), ["race_category.unknown", "email.duplicate_in_file", "status.invalid", "mystery.code"]);
    assert.deepEqual(groups[0]?.rows, [51, 52, 53, 60]);
    assert.equal(rowsText(groups[0]?.rows ?? []), "51, 52, 53 and 1 more");
    assert.equal(rowsText(groups[1]?.rows ?? []), "14, 215");
    assert.equal(rowsText([388]), "388");
    assert.equal(rowsText(Array.from({ length: 1003 }, (_, i) => i + 2)), "2, 3, 4 and 1,000 more");
    assert.equal(groups[3]?.problem, "mystery.code");
    assert.ok(isFileProblem("file.encoding") && !isFileProblem("row.malformed"));
  });
});

describe("roster list wording (P6-023)", () => {
  const bibs = (...b: string[]) => b.map((bibNumber) => ({ bibNumber }));

  it("says which bibs are on the page, or how many match the search", () => {
    assert.equal(pageLine([], false), "");
    assert.equal(pageLine(bibs("1007"), false), "Bib 1007: 1 runner on this page.");
    assert.equal(pageLine(bibs("1001", "1002", "1003"), false), "Bibs 1001 to 1003: 3 runners on this page, in bib order.");
    const hundred = bibs(...Array.from({ length: 100 }, (_, i) => String(1001 + i)));
    assert.equal(pageLine(hundred, false), "Bibs 1001 to 1100: 100 runners on this page, in bib order. The list scrolls.");
    assert.equal(pageLine(bibs("1002", "2214"), true), "2 runners match the search on this page, in bib order.");
    assert.equal(pageLine(bibs("1002"), true), "1 runner matches the search on this page, in bib order.");
  });

  it("tags only withdrawn, disputed and deleted runners", () => {
    assert.equal(runnerTag("active"), null);
    assert.equal(runnerTag("withdrawn"), "Withdrawn");
    assert.equal(runnerTag("disputed"), "Disputed");
    assert.equal(runnerTag("deleted"), "Deleted");
    assert.equal(runnerTag("on_hold"), "On hold");
  });

  it("keeps the open runner in roster links only when it is an id", () => {
    assert.equal(rosterPath(BASE, { q: "9017", cursor: ID, runner: ID2 }), `${BASE}/roster?q=9017&cursor=${ID}&runner=${ID2}`);
    assert.equal(rosterPath(BASE, { runner: "../x" }), `${BASE}/roster`);
    assert.equal(rosterPath(BASE, { runner: null }), `${BASE}/roster`);
  });

  it("formats counts and lists", () => {
    assert.equal(count(1240), "1,240");
    assert.equal(orList(["half"]), "half");
    assert.equal(orList(["half", "10k"]), "half or 10k");
    assert.equal(orList(["half", "10k", "fun-run"]), "half, 10k or fun-run");
  });
});

describe("roster page (P6-023 keeps P4-004 and P4-009)", () => {
  it("is owner/admin only and loads the roster, the open import and the race codes", () => {
    assert.match(page, /const \{ client, org, event \} = await requireEvent\(orgId, eventId, "roster"\);/);
    assert.match(squash(page), /importId \? load\(client\.get<ImportBatch>\(`\$\{api\}\/registrations\/imports\/\$\{importId\}`\)\) : null, load\(client\.get<Page<Registration>>\(`\$\{api\}\/registrations`, \{ cursor, q \}\)\),/);
    // The race codes only word the guide: a failure there never stops the page.
    assert.match(page, /client\.get<Page<Race>>\(`\$\{api\}\/races`\)\.catch\(\(\) => null\),/);
    assert.equal((page.match(/client\.get</g) ?? []).length, 3);
  });

  it("keeps every action and its form fields", () => {
    for (const action of ["importRoster", "finishImport", "addRegistration", "changeRegistrationEmail", "clearFaceEnrollment"]) {
      assert.ok(page.includes(`action={${action}}`), action);
    }
    for (const field of ['name="file"', 'name="importId"', 'name="impact"', 'name="intent" value="commit"', 'name="intent" value="discard"',
      'name="bibNumber"', 'name="email"', 'name="displayName"', 'name="raceCategory"', 'name="status"', 'name="registrationId"', 'name="q"',
      'name="runner"', 'name="cursor"', 'name="organizationId"', 'name="eventId"']) {
      assert.ok(page.includes(field), field);
    }
    // Import needs the check's token; with too many changes only Discard is offered.
    assert.match(page, /\{impact && !impact\.tooManyChanges \? \(/);
    assert.match(page, /This file changes the email or status of more than 1,000 runners already on the roster/);
    // Withdrawals or email changes confirm in a box listing them; otherwise Import submits straight away.
    assert.match(page, /const risky = impact !== null && \(impact\.emailChanges > 0 \|\| impact\.signInEnds > 0\);/);
    assert.match(page, /points=\{importWarningParts\(impact\)\}/);
  });

  it("confirms in boxes on the page, never the browser prompt", () => {
    assert.doesNotMatch(page, /window\.confirm|ConfirmButton/);
    assert.equal((page.match(/<ConfirmDialog/g) ?? []).length, 4);
    for (const title of ['title="Import this file?"', 'title="Discard this file?"', 'title="Correct this email?"', 'title="Clear this runner’s enrolled face?"']) {
      assert.ok(page.includes(title), title);
    }
    assert.match(dialog, /points\?: readonly string\[\];/);
    assert.match(squash(dialog), /\{points && points\.length > 0 \? \(? ?<ul className="hm-confirm__points">/);
  });

  it("offers clearing a face only as the existing action; no new biometric action", () => {
    assert.equal((page.match(/clearFaceEnrollment/g) ?? []).length, 2);
    assert.doesNotMatch(page, /face-settings|faceSearch|selfie\b.*action/);
  });

  it("opens a runner only from the page's own list, never a privacy-deleted one", () => {
    assert.match(page, /const open = runnerId \? \(roster\.items\.find\(\(r\) => r\.id === runnerId && r\.status !== "deleted"\) \?\? null\) : null;/);
    assert.match(page, /\{deleted \? <span className="hm-ros-none">Not shown<\/span> : r\.email\}/);
    assert.match(page, /<span className="hm-ros-none">No changes<\/span>/);
  });

  it("keeps the search, page and open runner after a correction or a clearing", () => {
    assert.equal((actions.match(/rosterPath\(s\.base, \{ cursor: form\.get\("cursor"\), q: form\.get\("q"\), runner: form\.get\("runner"\) \}\)/g) ?? []).length, 2);
  });

  it("says a file over 5 MB is too large, whether the page or the API finds it", () => {
    assert.match(actions, /throw new FormError\("file is too large", "roster_too_large"\);\n    let batch/);
    assert.match(actions, /if \(error instanceof ApiError && error\.status === 413\) throw new FormError\("file is too large", "roster_too_large"\);/);
    assert.equal(ERRORS.roster_too_large, "The file is over 5 MB. Split it into smaller files and check each one.");
    assert.equal(NOTICES.import_validated, "File validated. Review the preview, then import or discard.");
  });

  it("has one lime action a screen: Check file, or Import during a check", () => {
    // Runners redesign (22 Dec 2026): Import runners (hidden while the import is open), Check file,
    // Import rows (plain or confirmed) and Add runner (only with the add card open).
    assert.equal((page.match(/hm-btn--primary/g) ?? []).length, 5);
    assert.match(squash(page), /\{importOpen \? null : \( <Link className="hm-btn hm-btn--primary hm-btn--small" href=\{`\$\{base\}\/roster\?panel=import#import`\}>Import runners/);
    assert.match(page, /<button type="submit" className="hm-btn hm-btn--primary hm-btn--small">Check file<\/button>/);
    // The file picker is not drawn during a check, so Import is the only lime there.
    assert.match(squash(page), /if \(batch && stage === "check"\) \{/);
    assert.doesNotMatch(squash(page.slice(page.indexOf('if (batch && stage === "check")'), page.indexOf('} else if (batch && stage === "unreadable")'))), /drop\(/);
  });

  it("uses the board's words", () => {
    for (const text of [
      "The runners who can find their photos. Each signs in with their own email.",
      "Import runners from a CSV", "What the file needs", "Download the CSV template", "Any other column stops the file.", "Choose the CSV", "Up to 5 MB, 20,000 rows",
      "Check it", "Nothing is imported yet", "You confirm what changes", "already up to date", "On the roster and unchanged by the file.",
      "Nothing has changed yet. If the roster changes before you import, check the file again.",
      "The file could not be read, so nothing was imported", "The fixed CSV file", "Check another file to change the roster again.",
      "Discarded: nothing from this file was imported", "Search by bib, name or email", "No runners yet", "No runners match",
      "Correct the email", "Clear the enrolled face", "A row can have more than one problem.",
    ]) {
      assert.ok(squash(page).includes(text), text);
    }
  });

  it("ships no board samples or New tags", () => {
    for (const sample of ["Rivertown", "Amna", "Gul Mir", "2,340", "1,330", "example.invalid", "City Half", "is-new\">New", ">New<"]) {
      assert.ok(!page.includes(sample), sample);
    }
  });
});

describe("roster styles (P6-023)", () => {
  const selectors = (source: string) =>
    source
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/@(media|container)[^{]*\{/g, "")
      .split("}")
      .map((block) => block.split("{")[0]?.trim() ?? "")
      .filter(Boolean)
      .flatMap((s) => s.split(",").map((one) => one.trim()));

  it("styles only through hm- classes", () => {
    for (const selector of selectors(css)) assert.match(selector, /^\.hm(\b|-)/, selector);
  });

  it("has no transitions or animation, and keeps the list in its own 34rem pane", () => {
    assert.doesNotMatch(css, /transition\s*:|animation\s*:/);
    assert.match(css, /\.hm-ros-runlist \{[^}]*max-height: 34rem; overflow-y: auto;/);
    assert.match(css, /\.hm-ros-srhead th \{ height: 0;/);
    assert.match(page, /<div className="hm-ros-runhead" aria-hidden="true">/);
    assert.match(page, /<div className="hm-ros-runlist" tabIndex=\{0\} role="region" aria-label="Runners on this page">/);
  });

  it("gives every control a 44px target on phones and a visible focus", () => {
    assert.match(css, /@media \(max-width: 60rem\) \{\n  \.hm \.hm-ros-plain, \.hm \.hm-ros-plain--row \{ min-height: 44px; \}/);
    for (const focus of [".hm-ros-fold summary:focus-visible", ".hm-ros-runlist:focus-visible", '.hm-ros-drop input[type="file"]:focus-visible', ".hm-ros-search input:focus-visible"]) {
      assert.ok(css.includes(focus), focus);
    }
  });
});

describe("runners redesign (22 Dec 2026)", () => {
  const src = readFileSync(new URL("../src/app/dashboard/o/[orgId]/events/[eventId]/roster/page.tsx", import.meta.url), "utf8");

  it("leads with the list and opens the import and the add form on request, kept in the URL", () => {
    assert.match(src, /const panel = query\.panel === "import" \|\| query\.panel === "add" \? query\.panel : null;/);
    assert.match(src, /const importOpen = panel === "import" \|\| stage !== "choose" \|\| empty;/);
    assert.match(src, /const addOpen = panel === "add";/);
    assert.ok(src.indexOf("{importSection}") < src.indexOf('aria-labelledby="runners-title"'));
  });

  it("offers a template with the column headings only", () => {
    const csv = readFileSync(new URL("../public/templates/runner-list-template.csv", import.meta.url), "utf8");
    assert.equal(csv, "bib,email,status,display_name,race_category\r\n");
    assert.equal(src.match(/href="\/templates\/runner-list-template\.csv" download="runner-list-template\.csv"/g)?.length, 2);
  });
});
