import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { COOKIE_NOTICE_HEIGHT, COOKIE_NOTICE_KEY, COOKIE_NOTICE_TEXT, cookieNoticeShows, readCookieNoticeClosed, writeCookieNoticeClosed } from "../src/lib/cookie-notice.ts";

const source = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("P6-061 the notice shows on public and runner pages until it is closed, never in the dashboard", () => {
  for (const path of ["/", "/privacy", "/login", "/events/x", "/events/x/me", "/participant/orders", "/dashboards", null]) {
    assert.equal(cookieNoticeShows(path, false), true, String(path));
    assert.equal(cookieNoticeShows(path, true), false, String(path));
  }
  for (const path of ["/dashboard", "/dashboard/o/x"]) assert.equal(cookieNoticeShows(path, false), false, path);
});

test("P6-061 closing it is remembered, and blocked storage never breaks the page", () => {
  const saved = new Map<string, string>();
  const storage = { getItem: (k: string) => saved.get(k) ?? null, setItem: (k: string, v: string) => { saved.set(k, v); } };
  assert.equal(readCookieNoticeClosed(() => storage), false);
  writeCookieNoticeClosed(() => storage);
  assert.deepEqual([...saved], [[COOKIE_NOTICE_KEY, "1"]]);
  assert.equal(readCookieNoticeClosed(() => storage), true);
  const blocked = () => { throw new Error("SecurityError"); };
  assert.equal(readCookieNoticeClosed(blocked), false);
  assert.doesNotThrow(() => writeCookieNoticeClosed(blocked));
});

test("P6-061 every page carries it, and the page and the gallery's buy bar make room for it", () => {
  assert.match(source("src/app/layout.tsx"), /\{children\}<CookieNotice \/>/);
  assert.ok(source("src/app/system.css").includes(`body { padding-bottom: var(${COOKIE_NOTICE_HEIGHT}, 0px); }`));
  assert.ok(source("src/app/events/[eventId]/me/gallery.module.css").includes(`bottom: calc(var(${COOKIE_NOTICE_HEIGHT}, 0px) + var(--space-sm));`));
});

test("P6-061 the text stays true: the site loads no analytics or advertising package", () => {
  assert.match(COOKIE_NOTICE_TEXT, /No ads, no tracking/);
  const { dependencies } = JSON.parse(source("package.json")) as { dependencies: Record<string, string> };
  assert.deepEqual(Object.keys(dependencies).filter((name) => /analytic|gtag|pixel|posthog|segment|hotjar|plausible|sentry/i.test(name)), []);
});
