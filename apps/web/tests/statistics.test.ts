import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { axisDays, dayLabel, period, scale, steps, type AdminStatistics } from "../src/lib/statistics.ts";
import { createCounter, startsVisit, visitSource, type CountMessage, type PageStart } from "../src/lib/visit-count.ts";
import { countMessage, relayCount } from "../src/lib/visit-relay.ts";

const source = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const EVENT = "13000000-0000-4000-8000-000000000001";
const OTHER = "13000000-0000-4000-8000-000000000002";
const ORIGIN = "https://site.invalid";

describe("P6-065 what the browser counts", () => {
  const open = (start: Partial<PageStart> = {}) => {
    const sent: CountMessage[] = [];
    const counter = createCounter(
      { navigation: "navigate", referrer: "", origin: ORIGIN, pathname: "/", automated: false, ...start }, (m) => sent.push(m));
    return { sent, counter };
  };

  it("names where a visitor came from in one of five words", () => {
    for (const [referrer, name] of [
      ["", "unknown"], ["not a url", "unknown"], ["https://l.instagram.com/", "instagram"], ["https://www.google.com.pk/", "google"],
      ["https://www.google.com/", "google"], ["https://google.co.uk/", "google"], ["android-app://com.google.android.googlequicksearchbox/", "google"],
      ["https://lm.facebook.com/x?runner=1", "facebook"], ["https://news.example/a", "other"],
      ["https://notinstagram.com/", "other"], ["https://google.com.evil.example/", "other"], ["https://facebook.com.example/", "other"],
    ]) assert.equal(visitSource(referrer!), name, referrer);
  });

  it("counts a visit once per page load, and not a reload, a click inside the site or a staff page", () => {
    const { sent, counter } = open({ referrer: "https://www.instagram.com/" });
    counter.visit(); counter.visit();
    assert.deepEqual(sent, [{ kind: "visit", source: "instagram" }]);
    for (const start of [{ navigation: "reload" }, { navigation: "back_forward" }, { navigation: "" }, { referrer: `${ORIGIN}/about` },
      { automated: true }, { pathname: "/dashboard/admin" }, { pathname: "/login" }, { pathname: "/participant/orders" }]) {
      const page = open(start);
      page.counter.visit();
      assert.deepEqual(page.sent, [], JSON.stringify(start));
    }
    assert.equal(startsVisit("/events/x"), true);
    assert.equal(startsVisit("/authors"), true);
  });

  it("counts the event page, then the gallery after signing in, once each", () => {
    const { sent, counter } = open();
    counter.event(EVENT, false); counter.visit(); counter.event(EVENT, false);
    counter.event(EVENT, true); counter.event(EVENT, true);
    counter.event(OTHER, false);
    assert.deepEqual(sent.map((m) => m.kind), ["event_page", "visit", "gallery", "event_page"]);
  });

  it("counts a gallery reached after a reload of the sign-in step, not a reload of the gallery", () => {
    const signingIn = open({ navigation: "reload", pathname: `/events/${EVENT}` });
    signingIn.counter.event(EVENT, false); signingIn.counter.event(EVENT, true);
    assert.deepEqual(signingIn.sent, [{ kind: "gallery", eventId: EVENT }]);
    const reloaded = open({ navigation: "reload", pathname: `/events/${EVENT}` });
    reloaded.counter.event(EVENT, true);
    assert.deepEqual(reloaded.sent, []);
  });

  it("counts an event found by the site's own search or after a reload elsewhere, but no second visit", () => {
    for (const start of [
      { referrer: `${ORIGIN}/?q=city`, pathname: `/events/${EVENT}` }, { referrer: `${ORIGIN}/`, pathname: "/" },
      { navigation: "reload", referrer: "https://www.google.com/", pathname: "/" }, { referrer: `${ORIGIN}/events/${OTHER}`, pathname: `/events/${EVENT}` },
    ]) {
      const { sent, counter } = open(start);
      counter.event(EVENT, false); counter.visit();
      assert.deepEqual(sent.map((m) => m.kind), ["event_page"], JSON.stringify(start));
    }
    const { sent, counter } = open({ referrer: `${ORIGIN}/?q=city`, pathname: `/events/${EVENT}` });
    counter.event(EVENT, false);
    assert.deepEqual(sent, [{ kind: "event_page", eventId: EVENT, source: "unknown" }]);
  });

  it("does not count the event or gallery again on a reload or on coming back from the orders", () => {
    for (const start of [
      { navigation: "reload", pathname: `/events/${EVENT}` }, { navigation: "back_forward", pathname: `/events/${EVENT.toUpperCase()}` },
      { referrer: `${ORIGIN}/participant/orders`, pathname: `/events/${EVENT}` }, { referrer: `${ORIGIN}/events/${EVENT}/me/face`, pathname: `/events/${EVENT}` },
      { referrer: "https://pay.example/", pathname: "/participant/orders/1/return" }, { automated: true },
    ]) {
      const { sent, counter } = open(start);
      if (!start.pathname?.startsWith("/events")) counter.visit();
      counter.event(EVENT, true); counter.visit();
      assert.deepEqual(sent, [], JSON.stringify(start));
    }
  });

  it("relies on the browser telling this site, and only this site, where a page load came from", async () => {
    const { default: config } = await import("../next.config.ts");
    const site = (await config.headers!()).find((rule) => rule.source === "/:path*");
    assert.equal(site?.headers.find((header) => header.key === "Referrer-Policy")?.value, "same-origin");
  });

  it("saves nothing in the browser, and every page and the event page carry the counter", () => {
    for (const file of ["src/lib/visit-count.ts", "src/components/VisitCounter.tsx", "src/lib/visit-relay.ts"])
      assert.doesNotMatch(source(file), /localStorage|sessionStorage|document\.cookie|indexedDB|console\./, file);
    assert.match(source("src/app/layout.tsx"), /<VisitCounter \/><\/body>/);
    assert.match(source("src/app/events/[eventId]/page.tsx"), /<EventCounter eventId=\{eventId\} signedIn=\{signedIn\} \/>/);
  });
});

describe("P6-065 the relay to the API", () => {
  const relay = async (body: unknown, { headers = {}, staff = false, fail = false } = {}) => {
    const calls: { url: string; init: RequestInit }[] = [];
    const fetchImpl = (async (url: string, init: RequestInit) => {
      calls.push({ url, init });
      if (fail) throw new Error("down");
      return new Response(null, { status: 204 });
    }) as unknown as typeof fetch;
    const response = await relayCount(
      new Request(`${ORIGIN}/api/visits`, {
        method: "POST", body: typeof body === "string" ? body : JSON.stringify(body),
        headers: { origin: ORIGIN, "user-agent": "Mozilla/5.0 (Linux; Android 14; CUBOT KINGKONG)", cookie: "secret=1", ...headers },
      }),
      { api: { baseUrl: "https://api.invalid", webOrigin: ORIGIN, proxySecret: "p".repeat(32), clientSource: "192.0.2.1", fetchImpl }, staff });
    return { status: response.status, calls };
  };

  it("sends only the known fields, without the cookie or browser name", async () => {
    const { status, calls } = await relay({ kind: "event_page", eventId: EVENT, source: "google", email: "a@example.invalid" });
    assert.equal(status, 204);
    assert.equal(calls[0]!.url, "https://api.invalid/v1/statistics/counts");
    assert.deepEqual(JSON.parse(String(calls[0]!.init.body)), { kind: "event_page", eventId: EVENT, source: "google" });
    const headers = new Headers(calls[0]!.init.headers);
    assert.equal(headers.get("cookie"), null);
    assert.equal(headers.get("user-agent"), null);
  });

  it("drops staff, robots and anything unknown, and always answers its own pages the same", async () => {
    const visit = { kind: "visit", source: "unknown" };
    for (const [body, options] of [
      [visit, { staff: true }], [visit, { headers: { "user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1)" } }],
      [{ kind: "sign_in", eventId: EVENT }, {}], [{ kind: "visit", source: "x" }, {}], [{ kind: "gallery", eventId: "x" }, {}],
      ["null", {}], ["{", {}], [`${JSON.stringify(visit)}${" ".repeat(400)}`, {}],
    ] as const) {
      const { status, calls } = await relay(body, options);
      assert.equal(status, 204);
      assert.equal(calls.length, 0, JSON.stringify(body));
    }
    assert.equal((await relay(visit, { fail: true })).status, 204);
    const foreign = await relay(visit, { headers: { origin: "https://evil.example" } });
    assert.equal(foreign.status, 403);
    assert.equal(foreign.calls.length, 0);
    assert.equal(countMessage("[]"), null);
  });
});

describe("P6-065 the Statistics page", () => {
  const data = (values: Partial<AdminStatistics>): AdminStatistics => ({
    countingSince: "2026-12-03", firstDay: "2026-12-03", lastDay: "2027-01-01", visits: 0, eventPages: 0, signIns: 0, galleries: 0,
    ordersStarted: 0, ordersPaid: 0, days: [], sources: { unknown: 0, instagram: 0, google: 0, facebook: 0, other: 0 }, events: [], choices: [], ...values,
  });

  it("compares each step with the one before, also when a step is empty or larger", () => {
    assert.deepEqual(steps(data({ eventPages: 3100, signIns: 1240, galleries: 1180, ordersStarted: 405, ordersPaid: 312 })).map((s) => s.note),
      ["Everyone starts here", "40% of the step before", "95% of the step before", "34% of the step before", "77% of the step before"]);
    assert.deepEqual(steps(data({ eventPages: 1000, signIns: 2, galleries: 3 })).map((s) => s.note),
      ["Everyone starts here", "Under 1% of the step before", "More than the step before", "0% of the step before", "Nobody at the step before"]);
    assert.ok(steps(data({})).every((s) => s.width === 0));
  });

  it("draws round gridlines and keeps the axis short", () => {
    assert.deepEqual(scale(640).lines, [200, 400, 600]);
    assert.deepEqual(scale(3).lines, [1, 2, 3]);
    assert.deepEqual(scale(0).lines, [1]);
    for (const highest of [1, 7, 99, 100, 101, 12345]) {
      const { top, lines } = scale(highest);
      assert.ok(top > highest && lines.length >= 1 && lines.length <= 5, String(highest));
    }
    assert.deepEqual(axisDays(30), [0, 10, 19, 29]);
    assert.deepEqual(axisDays(2), [0, 1]);
  });

  it("reads the filters safely, and writes days as they are in every timezone", () => {
    assert.equal(period("90"), "90");
    assert.equal(period("constructor"), "30");
    assert.equal(dayLabel("2027-01-01"), "1 Jan");
    assert.equal(dayLabel("2027-01-01", "long"), "1 January 2027");
  });

  it("is for platform admins only and says what is never saved", () => {
    const page = source("src/app/dashboard/admin/statistics/page.tsx");
    assert.match(page, /if \(!viewer\.platformAdmin\) notFound\(\);/);
    assert.match(page, /No names, emails, bib numbers or faces\. No cookies, and nothing is sent to another company\./);
    assert.doesNotMatch(source("src/app/dashboard/admin/statistics/statistics.css"), /#[0-9a-f]{3,8}\b|animation|transition/i);
  });
});
