// Real server page rendering with synthetic API responses; no network or credentials.
import { registerHooks } from "node:module";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === "next/link" || specifier === "next/navigation") return nextResolve(specifier + ".js", context);
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
  // Next.js replaces this marker module; plain Node would refuse it.
  if (url.includes("/node_modules/server-only/")) return { shortCircuit: true, format: "module", source: "" };
  if (url.endsWith(".css")) return { shortCircuit: true, format: "module", source: "" };
  if (url.endsWith("/server/staff.ts")) return { shortCircuit: true, format: "module", source: `
    export async function requireViewer() { return globalThis.adminFixture; }
    export async function staffClient() { return globalThis.adminFixture.client; }
    export async function load(value) { return await value; }
    export async function act() { throw new Error("NO_MUTATIONS_IN_RENDER"); }
  ` };
  if (/\/next\/link\.js$/.test(url)) return { shortCircuit: true, format: "module", source: `
    import { createElement } from "react";
    export default function Link({href,children,className}) {
      return createElement("a", {href,className}, children);
    }
    export function useLinkStatus() { return { pending: false }; }
  ` };
  if (/\/next\/navigation\.js$/.test(url)) return { shortCircuit: true, format: "module", source: `
    export function notFound() { throw new Error("NOT_FOUND"); }
  ` };
  return nextLoad(url, context);
} });
const org = "10000000-0000-4000-8000-000000000001";
const eventId = "13000000-0000-4000-8000-000000000001";
const counts = { organizations: 2, events: 3, liveEvents: 1, draftEvents: 1, archivedEvents: 1,
  staff: 4, registrations: 1250, photos: 5480, publishedPhotos: 5100, processingJobs: 12,
  failedJobs: 2, orders: 200, testOrders: 3, money: [{ currency: "PKR", salesMinor: "12005000",
    refundedMinor: "50000", pendingRefundMinor: "20000", paidOutMinor: "11000000", balanceMinor: "955000" }] };
const event = { id: eventId, organizationId: org, organizationName: "Synthetic Sports",
  organizationStatus: "active", name: "Synthetic City Marathon", slug: "city-marathon",
  status: "published", startsAt: "2027-01-12T03:00:00Z", timezoneName: "Asia/Karachi",
  locationLabel: "Synthetic park", galleryMode: "paid", createdAt: "2026-12-01T00:00:00Z",
  publishedAt: "2026-12-02T00:00:00Z", brandPrimaryColor: "#29245C", version: "a".repeat(32),
  paymentsEnabled: true, faceIndexingEnabled: true, faceSearchEnabled: true, faceRetentionUntil: null,
  races: [{ id: org, name: "Half marathon", code: "half", distanceM: 21097, status: "active", sortOrder: 1 }],
  checkpoints: [{ id: eventId, raceId: org, name: "Finish", distanceM: 21097, status: "active", sortOrder: 1 }],
  products: [{ id: org, kind: "single_photo", priceMinor: "50000", currency: "PKR", active: true }] };
const organizations = [
  { id: org, name: "Synthetic Sports", slug: "synthetic", status: "active", createdAt: "2026-12-01T00:00:00Z" },
  { id: "10000000-0000-4000-8000-000000000002", name: "Synthetic Pending", slug: "synthetic-pending", status: "pending", createdAt: "2026-12-02T00:00:00Z" },
  { id: "10000000-0000-4000-8000-000000000003", name: "Synthetic Suspended", slug: "synthetic-suspended", status: "suspended", createdAt: "2026-12-03T00:00:00Z" },
  { id: "10000000-0000-4000-8000-000000000004", name: "Synthetic Closed", slug: "synthetic-closed", status: "closed", createdAt: "2026-12-04T00:00:00Z" },
];
const job = (category, status, attemptCount, maxAttempts, retryable) => ({ jobId: "14000000-0000-4000-8000-00000000000" + (category.length % 10),
  organizationId: org, eventId, category, jobKind: category, status, processingVersion: null, attemptCount, maxAttempts,
  errorCode: null, recordedAt: "2026-12-17T09:42:00Z", finishedAt: null, retryable,
  retryReason: retryable ? "eligible_cleanup" : "unsupported_recovery" });
const jobs = [job("bib_rematch", "dead_letter", null, null, false), job("processing", "failed", 2, 5, false),
  job("upload_cleanup", "dead_letter", 5, 5, true)];
const payouts = { organizationId: org, balances: counts.money.map(({ pendingRefundMinor, ...row }) => ({ ...row, pendingRefundMinor })),
  payouts: [{ id: eventId, currency: "PKR", amountMinor: "11000000", paidOn: "2026-12-15", transferReference: "SYNTHETIC-REF-1", createdAt: "2026-12-15T00:00:00Z" }] };
const visits = [62,70,75,81,90,104,118,132,160,245,640,520,390,310,255,210,178,150,132,121,110,98,84,71,66,74,80,72,64,58];
const statistics = { countingSince: "2026-12-03", firstDay: "2026-12-03", lastDay: "2027-01-01", visits: visits.reduce((a, b) => a + b),
  eventPages: 3100, signIns: 1240, galleries: 1180, ordersStarted: 405, ordersPaid: 312,
  days: visits.map((n, i) => ({ day: new Date(Date.UTC(2026, 11, 3 + i)).toISOString().slice(0, 10), visits: n })),
  sources: { unknown: 1980, instagram: 1310, google: 905, facebook: 420, other: 205 },
  events: [{ id: eventId, name: "Synthetic City Marathon", startsAt: "2026-12-13T03:00:00Z", timezoneName: "Asia/Karachi", visits: 2140, signIns: 890, galleries: 850, ordersPaid: 236 },
    { id: org, name: "Synthetic Lakeside 10K", startsAt: null, timezoneName: "Asia/Karachi", visits: 960, signIns: 350, galleries: 330, ordersPaid: 76 }],
  choices: [{ id: eventId, name: "Synthetic City Marathon" }, { id: org, name: "Synthetic Lakeside 10K" }] };
const noStatistics = { countingSince: null, firstDay: null, lastDay: "2027-01-01", visits: 0, eventPages: 0, signIns: 0, galleries: 0,
  ordersStarted: 0, ordersPaid: 0, days: [], sources: { unknown: 0, instagram: 0, google: 0, facebook: 0, other: 0 }, events: [], choices: [] };
const firstDay = { ...noStatistics, countingSince: "2027-01-01", firstDay: "2027-01-01", visits: 3, days: [{ day: "2027-01-01", visits: 3 }] };
const approvals = [
  { eventId, organizationId: org, organizationName: "Synthetic Sports", name: "Synthetic City 10K",
    startsAt: "2027-03-14T03:00:00Z", timezoneName: "Asia/Karachi", locationLabel: "Synthetic park",
    listingVersion: "b".repeat(32), logoVersion: null, coverVersion: "c".repeat(16), currentLogoVersion: null,
    currentCoverVersion: null, submittedAt: "2026-12-31T00:00:00Z", earlierEvents: 0, ownerEmail: "owner@example.invalid" },
  { eventId: "13000000-0000-4000-8000-000000000002", organizationId: org, organizationName: "Synthetic Sports",
    name: "Synthetic Harbour Half", startsAt: null, timezoneName: "Asia/Karachi", locationLabel: null,
    listingVersion: null, logoVersion: "d".repeat(16), coverVersion: "e".repeat(16), currentLogoVersion: null,
    currentCoverVersion: "f".repeat(16), submittedAt: "2026-12-31T01:00:00Z", earlierEvents: 3, ownerEmail: null },
];
const queries = [];
let empty = false;
globalThis.adminFixture = { viewer: { platformAdmin: true, organizations: [] }, client: {
  async get(path, query) {
    queries.push({path,query});
    if (path === "/v1/admin/organizations") return {items: organizations};
    if (path === "/v1/admin/statistics") return empty === "first day" ? firstDay : empty ? noStatistics : statistics;
    if (path === "/v1/admin/approvals") return { items: empty ? [] : approvals };
    if (path === "/v1/admin/photo-emails") return empty ? Promise.reject(new Error("not now")) : { dailyLimit: globalThis.photoEmailLimit ?? 0, usedToday: 40 };
    if (path === "/v1/admin/overview") return { ...counts, money: empty ? [] : counts.money };
    if (path === "/v1/admin/failed-jobs") return { items: empty ? [] : jobs, nextCursor: null };
    if (path.endsWith("/payouts")) return empty ? { organizationId: org, balances: [], payouts: [] } : payouts;
    if (path === "/v1/admin/payment-simulator/next-refund") return { outcome: "approved" };
    if (path.endsWith("/details")) return organizations[0];
    if (path.endsWith("/overview")) return { ...counts, money: empty ? [] : counts.money };
    if (path.endsWith("/staff")) return {items: empty ? [] : [{ id: org, displayName: "Synthetic Staff", role: "owner", status: "active", userStatus: "active", createdAt: organizations[0].createdAt }], nextCursor: "next-staff"};
    if (path === "/v1/admin/events") return {items: empty ? [] : [event], nextCursor: empty ? null : "13000000-0000-4000-8000-000000000002"};
    if (path === "/v1/admin/activity") return {items: empty ? [] : [{ id: org, organizationId: org, eventId,
      action: "event.admin_updated", resourceType: "event", resourceId: eventId, occurredAt: "2026-12-18T00:00:00Z" }], nextCursor: null};
    return {event, overview: counts};
  },
} };
const pages = {
  approvals: (await import("../../src/app/dashboard/admin/approvals/page.tsx")).default,
  events: (await import("../../src/app/dashboard/admin/events/page.tsx")).default,
  organization: (await import("../../src/app/dashboard/admin/organizations/[organizationId]/page.tsx")).default,
  event: (await import("../../src/app/dashboard/admin/events/[eventId]/page.tsx")).default,
  activity: (await import("../../src/app/dashboard/admin/activity/page.tsx")).default,
  overview: (await import("../../src/app/dashboard/admin/page.tsx")).default,
  jobs: (await import("../../src/app/dashboard/admin/jobs/page.tsx")).default,
  payouts: (await import("../../src/app/dashboard/admin/payouts/page.tsx")).default,
  statistics: (await import("../../src/app/dashboard/admin/statistics/page.tsx")).default,
};
const html = {};
const args = { params: Promise.resolve({ eventId, organizationId: org }), searchParams: Promise.resolve({}) };
const payoutArgs = { ...args, searchParams: Promise.resolve({ organizationId: org }) };
for (const [name, Page] of Object.entries(pages)) html[name] = renderToStaticMarkup(await Page(name === "payouts" ? payoutArgs : args));
html.payoutsPicker = renderToStaticMarkup(await pages.payouts(args));
const asked = async (searchParams) => renderToStaticMarkup(await pages.statistics({ ...args, searchParams: Promise.resolve(searchParams) }));
html.statisticsTable = await asked({ eventId, days: "90", view: "table" });
html.statisticsQueries = JSON.stringify(queries.filter((q) => q.path === "/v1/admin/statistics").map((q) => q.query));
html.approvalsImage = renderToStaticMarkup(await pages.approvals({ ...args, searchParams: Promise.resolve({ event: approvals[1].eventId }) }));
globalThis.photoEmailLimit = 1500;
html.photoEmailsOn = renderToStaticMarkup(await pages.overview(args));
event.hidden = true;
html.hiddenEvent = renderToStaticMarkup(await pages.event(args));
html.hiddenEvents = renderToStaticMarkup(await pages.events(args));
empty = "first day";
html.statisticsFirstDay = await asked({ days: "nonsense", eventId: "nonsense" });
empty = true;
html.emptyApprovals = renderToStaticMarkup(await pages.approvals(args));
html.emptyStatistics = renderToStaticMarkup(await pages.statistics(args));
html.emptyEvents = renderToStaticMarkup(await pages.events(args));
html.emptyOrganization = renderToStaticMarkup(await pages.organization(args));
html.emptyActivity = renderToStaticMarkup(await pages.activity(args));
html.emptyOverview = renderToStaticMarkup(await pages.overview({ ...args, searchParams: Promise.resolve({ q: "nothing-matches" }) }));
html.emptyJobs = renderToStaticMarkup(await pages.jobs(args));
html.emptyPayouts = renderToStaticMarkup(await pages.payouts(payoutArgs));
globalThis.adminFixture.viewer.platformAdmin = false;
queries.length = 0;
const denied = [];
for (const [name, Page] of Object.entries(pages)) {
  try { await Page(args); } catch (error) { if (error.message === "NOT_FOUND") denied.push(name); else throw error; }
}
if (process.env.ADMIN_PREVIEW_DIR) {
  const dir = resolve(process.env.ADMIN_PREVIEW_DIR);
  mkdirSync(dir, { recursive: true });
  const web = fileURLToPath(new URL("../..", import.meta.url));
  const css = ["src/app/globals.css", "src/app/system.css", "src/app/dashboard/o/[orgId]/(org)/payouts/payouts.css", "src/app/dashboard/admin/admin.css", "src/app/dashboard/admin/approvals/approvals.css", "src/app/dashboard/admin/statistics/statistics.css"]
    .map((file) => readFileSync(resolve(web, file), "utf8")).join("\n");
  for (const [name, body] of Object.entries(html)) writeFileSync(resolve(dir, name + ".html"),
    `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Platform admin preview</title><style>${css}</style><body>${body}</body></html>`);
}
process.stdout.write(JSON.stringify({html,denied,unauthorizedCalls: queries.length}));
