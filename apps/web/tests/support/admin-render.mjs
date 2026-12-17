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
const organizations = [{ id: org, name: "Synthetic Sports", slug: "synthetic", status: "active", createdAt: "2026-12-01T00:00:00Z" }];
const queries = [];
let empty = false;
globalThis.adminFixture = { viewer: { platformAdmin: true, organizations: [] }, client: {
  async get(path, query) {
    queries.push({path,query});
    if (path === "/v1/admin/organizations") return {items: organizations};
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
  events: (await import("../../src/app/dashboard/admin/events/page.tsx")).default,
  organization: (await import("../../src/app/dashboard/admin/organizations/[organizationId]/page.tsx")).default,
  event: (await import("../../src/app/dashboard/admin/events/[eventId]/page.tsx")).default,
  activity: (await import("../../src/app/dashboard/admin/activity/page.tsx")).default,
};
const html = {};
const args = { params: Promise.resolve({ eventId, organizationId: org }), searchParams: Promise.resolve({}) };
for (const [name, Page] of Object.entries(pages)) html[name] = renderToStaticMarkup(await Page(args));
empty = true;
html.emptyEvents = renderToStaticMarkup(await pages.events(args));
html.emptyOrganization = renderToStaticMarkup(await pages.organization(args));
html.emptyActivity = renderToStaticMarkup(await pages.activity(args));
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
  const css = readFileSync(resolve(web, "src/app/globals.css"), "utf8") + readFileSync(resolve(web, "src/app/dashboard/admin/admin.css"), "utf8");
  for (const [name, body] of Object.entries(html)) writeFileSync(resolve(dir, name + ".html"),
    `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Platform admin preview</title><style>${css}</style><body>${body}</body></html>`);
}
process.stdout.write(JSON.stringify({html,denied,unauthorizedCalls: queries.length}));
