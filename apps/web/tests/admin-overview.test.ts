import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import { adminDate, adminUrl, first, eventStatus, utcInput } from "../src/lib/admin-overview.ts";

describe("platform administrator navigation", () => {
  it("encodes all filters and opaque cursors without changing their meaning", () => {
    const result = adminUrl("/dashboard/admin/activity", { q: "City & Coast", cursor: "2026-12-18T00:00:00+00:00|id", empty: null });
    const parsed = new URL(result, "https://example.invalid");
    assert.equal(parsed.searchParams.get("q"), "City & Coast");
    assert.equal(parsed.searchParams.get("cursor"), "2026-12-18T00:00:00+00:00|id");
    assert.equal(parsed.searchParams.has("empty"), false);
    assert.equal(adminUrl("/dashboard/admin/events", {}), "/dashboard/admin/events");
  });
  it("renders an event's local time and uses UTC for the edit field", () => {
    assert.equal(adminDate("2027-01-12T03:00:00Z", "Asia/Karachi"), "12 Jan 2027, 08:00");
    assert.equal(utcInput("2027-01-12T08:00:00+05:00"), "2027-01-12T03:00:00.000");
    assert.equal(adminDate(null), "Not scheduled");
    assert.equal(utcInput(null), "");
    assert.equal(eventStatus("published"), "published");
    assert.equal(eventStatus("suspended"), undefined);
    assert.equal(first(["a", "b"]), "a");
  });
});
describe("actual platform administrator pages", () => {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "./tests/support/admin-render.mjs"], {
    cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8", timeout: 60000,
  });
  assert.equal(result.status, 0, result.stderr);
  const data = JSON.parse(result.stdout);
  it("refuses organizer-only viewers before making any oversight request", () => {
    assert.deepEqual(data.denied.sort(), ["activity", "event", "events", "organization"]);
    assert.equal(data.unauthorizedCalls, 0);
  });
  it("links organizations to their events and retains event-list pagination", () => {
    assert.match(data.html.events, /Synthetic City Marathon/);
    assert.match(data.html.events, /\/dashboard\/admin\/events\/13000000/);
    assert.match(data.html.events, /Next page/);
    assert.match(data.html.organization, /Synthetic Staff/);
    assert.match(data.html.organization, /Next staff page/);
  });
  it("shows operating counts, exact money, test-mode wording and the audited editor", () => {
    assert.match(data.html.event, /1,250/);
    assert.match(data.html.event, /PKR 120050.00/);
    assert.match(data.html.event, /test-mode orders/);
    assert.match(data.html.event, /name="expectedVersion" value="a{32}"/);
    assert.match(data.html.event, /Start date and time \(UTC\)/);
    assert.match(data.html.event, /Half marathon/);
    assert.match(data.html.event, /Finish/);
  });
  it("shows activity and usable empty states", () => {
    assert.match(data.html.activity, /event.admin_updated/);
    assert.match(data.html.emptyEvents, /No events match/);
    assert.match(data.html.emptyOrganization, /No staff memberships/);
    assert.match(data.html.emptyActivity, /No activity matches/);
  });
});
