import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

// Dashboard redesign (22 Dec 2026): a downloadable runner list template on the Runners page.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(`${WEB}${path}`, "utf8");

describe("runner list template", () => {
  it("holds only the column headings the import accepts, with no sample runner", () => {
    const csv = read("public/templates/runner-list-template.csv");
    assert.equal(csv, "bib,email,status,display_name,race_category\r\n");
    // Every heading is a column name the API's roster import maps (apps/api roster.py).
    const api = readFileSync(`${WEB}../api/src/marathon_api/roster.py`, "utf8");
    for (const name of csv.trim().split(",")) assert.match(api, new RegExp(`"${name}": "`), name);
  });

  it("is linked from the Runners page", () => {
    const page = read("src/app/dashboard/o/[orgId]/events/[eventId]/roster/page.tsx");
    assert.equal(page.match(/href="\/templates\/runner-list-template\.csv" download="runner-list-template\.csv"/g)?.length, 2);
  });
});

describe("organizer help (dashboard redesign)", () => {
  const page = read("src/app/dashboard/o/[orgId]/(org)/help/page.tsx");

  it("checks membership and states the rules the product enforces", () => {
    assert.match(page, /const \{ org \} = await requireOrg\(\(await params\)\.orgId\);/);
    assert.match(page, /if \(!roleAllows\(org\.role, "manage"\) && !roleAllows\(org\.role, "billing"\)\) notFound\(\);/);
    assert.match(page, /Uploads work only while the event’s upload window is open, for everyone\./);
    for (const text of [
      "Only photos that pass checks after it is on are scanned.",
      "Required columns: bib, email and status (active or withdrawn).",
      "including photos they already bought",
      "An archived event can’t be published again.",
      "It is taken off when fotosho pays you.",
    ]) assert.ok(page.includes(text), text);
    assert.doesNotMatch(page, /invoiced separately/i);
  });
});
