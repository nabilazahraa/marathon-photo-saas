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
    assert.deepEqual(data.denied.sort(), ["activity", "approvals", "event", "events", "jobs", "organization", "overview", "payouts", "statistics"]);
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
    assert.match(data.html.event, /PKR 120,050/);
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
  it("P6-069: the daily limit of photo emails, off until a number is set", () => {
    const { overview, photoEmailsOn, emptyOverview } = data.html;
    assert.match(overview, /<strong>Off\.<\/strong> Organizers can’t email runners/);
    const field = /<input(?=[^>]* name="dailyLimit")[^>]*>/.exec(overview)?.[0] ?? "";
    for (const part of ['type="number"', 'required=""', 'min="0"', 'max="20000"', 'value="0"']) assert.ok(field.includes(part), part);
    assert.match(photoEmailsOn, /<strong>On\.<\/strong> 40 of 1,500 used today, for all organizers together\. An email that couldn’t be sent counts too\./);
    // Without an answer the rest of the page still opens, and no form could overwrite the number.
    assert.match(emptyOverview, /Photo emails<\/h2><p>Not loaded\. Reload to try again\./);
    assert.doesNotMatch(emptyOverview, /name="dailyLimit"/);
    // One lime button on the page: New organization.
    assert.equal(overview.match(/hm-btn--primary/g)?.length, 1);
  });
  it("P6-065: the statistics, their table view for one event, and the first days", () => {
    const { statistics, statisticsTable, statisticsFirstDay, emptyStatistics, statisticsQueries } = data.html;
    assert.match(statistics, /4,820<\/span><span class="hm-ad-stand__what">Visits/);
    assert.match(statistics, /Out of 405 started/);
    assert.match(statistics, /40% of the step before/);
    assert.match(statistics, /3 December 2026 to 1 January 2027/);
    assert.match(statistics, /<strong>640<\/strong> on 13 Dec/);
    assert.equal(statistics.match(/<title>\d+ \w+: [\d,]+ visits<\/title>/g).length, 30);
    assert.match(statistics, /href="\/dashboard\/admin\/statistics\?days=30&amp;view=table"/);
    assert.match(statisticsTable, /<td>1 January 2027<\/td><td class="hm-ad-num">58<\/td>/);
    assert.doesNotMatch(statisticsTable, /By event|<svg/);
    assert.match(statisticsTable, /To this event’s page/);
    assert.deepEqual(JSON.parse(statisticsQueries), [{ days: "30" }, { days: "90", eventId: "13000000-0000-4000-8000-000000000001" }]);
    assert.match(statisticsFirstDay, /1 January 2027, since counting started/);
    assert.match(statisticsFirstDay, /No event page was opened in these dates/);
    assert.match(emptyStatistics, /Nothing has been counted yet/);
    assert.doesNotMatch(emptyStatistics, /NaN|undefined|<svg/);
  });
  it("P6-040: overview order, needs-you counts from loaded data, and no fee-contract forms", () => {
    const html = data.html.overview;
    const at = (text: string) => html.indexOf(text);
    assert.ok(at("Waiting for approval") > 0 && at("Waiting for approval") < at("Sales and balances"));
    assert.ok(at("Sales and balances") < at("Organizations, scrolls") && at("Organizations, scrolls") < at("The platform"));
    assert.ok(at("The platform") < at("Create as pending"));
    // One organization in the synthetic list is pending; the failed count and balance are the API's.
    assert.match(html, /hm-ad-stand__n">1<\/span><span class="hm-ad-stand__what">Waiting for approval/);
    assert.match(html, /hm-ad-stand__n">2<\/span><span class="hm-ad-stand__what">Failed processing/);
    assert.match(html, /PKR 9,550<\/span><span class="hm-ad-stand__what">Owed to organizers/);
    assert.match(html, /href="\/dashboard\/admin\/jobs"/);
    assert.match(html, /Fotosho’s fee is 20% of each sale/);
    assert.doesNotMatch(html, /[Ff]ee contract|fixedFeeMinor|participantTierLimit|Fotosho’s 20%<|Can be paid now/);
    assert.equal(html.match(/hm-btn--primary/g)?.length, 1, "one lime button");
    assert.match(html, /Lowercase letters, digits and single hyphens\./);
    assert.match(html, /Then approve it in the list and invite its owner by email\./);
    assert.doesNotMatch(html, />New</);
  });
  it("P6-040: Approve and Reactivate are ink; Invite owner only on pending and active organizations", () => {
    const html = data.html.overview;
    assert.match(html, /hm-ad-ink">Approve</);
    assert.match(html, /hm-ad-ink">Reactivate</);
    assert.match(html, /hm-btn--secondary">Suspend</);
    assert.equal(html.match(/>Invite owner</g)?.length, 2);
    assert.match(html, /aria-label="Owner email for Synthetic Sports"/);
    assert.match(html, /aria-label="Owner email for Synthetic Pending"/);
    assert.doesNotMatch(html, /Owner email for Synthetic (Suspended|Closed)/);
    assert.match(html, /Reactivate it first to invite an owner/);
    assert.match(html, /Closed: no changes/);
    assert.match(data.html.emptyOverview, /No organizations match that search\./);
    assert.match(data.html.emptyOverview, /No recorded platform collections or payouts yet\./);
    assert.match(data.html.emptyOverview, /None yet<\/span><span class="hm-ad-stand__what">Owed to organizers/);
  });
  it("P6-040: failed jobs keep the API order, count the loaded page and retry only an eligible cleanup", () => {
    const html = data.html.jobs;
    assert.ok(html.indexOf("Bib rematch") < html.indexOf("Processing") && html.indexOf("Processing") < html.indexOf("Upload cleanup"));
    assert.match(html, /hm-ad-stand__n">1<\/span><span class="hm-ad-stand__what">Can be retried/);
    assert.match(html, /hm-ad-stand__n">1<\/span><span class="hm-ad-stand__what">Failed/);
    assert.match(html, /hm-ad-stand__n">2<\/span><span class="hm-ad-stand__what">Dead letter/);
    assert.equal(html.match(/Reset attempts and retry/g)?.length, 1);
    assert.equal(html.match(/>Retry<\/button>/g)?.length, 1);
    assert.match(html, /hm-ad-num">None<\/td>/);
    assert.match(html, /hm-ad-num">5 \/ 5<\/td>/);
    assert.doesNotMatch(html, /hm-btn--primary/);
    assert.match(data.html.emptyJobs, /No failed or dead-lettered jobs\./);
  });
  it("P6-040: organizer payouts show the API ledger, one lime button and the simulation as before", () => {
    const html = data.html.payouts;
    assert.match(html, /How the balance is worked out/);
    assert.match(html, /Owed to the organizer/);
    assert.match(html, /PKR 9,550/);
    assert.match(html, /SYNTHETIC-REF-1/);
    assert.match(html, /Last payout/);
    assert.equal(html.match(/hm-btn--primary/g)?.length, 1);
    assert.match(html, /hm-btn--primary">Record payout</);
    assert.match(html, /name="amount"/);
    assert.match(html, /name="transferReference"/);
    assert.match(html, /The next refund request will be <strong>approved<\/strong>/);
    assert.match(html, /name="outcome" value="declined"/);
    assert.match(html, /Decline the next refund/);
    assert.doesNotMatch(html, /Fotosho’s 20%<|Can be paid now|More than|>New</);
    assert.doesNotMatch(data.html.payoutsPicker, /Record payout/);
    assert.match(data.html.payoutsPicker, /Payment simulation/);
    assert.match(data.html.emptyPayouts, /No sales yet\./);
    assert.match(data.html.emptyPayouts, /Nothing to pay out yet\./);
    assert.match(data.html.emptyPayouts, /No payouts yet\./);
  });
  it("P6-040: activity shows Platform only without an organization and the org staff table hides contact details", () => {
    assert.doesNotMatch(data.html.activity, />Platform</);
    assert.doesNotMatch(data.html.organization, /@|example\.invalid/);
    assert.match(data.html.organization, /Contact information and sign-in identifiers are not shown/);
  });
});
