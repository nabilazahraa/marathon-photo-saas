import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError } from "../src/lib/api-client.ts";
import { IMMUTABLE, MISSING, SHORT, proxyBranding, type FetchImage } from "../src/lib/branding-proxy.ts";

const EVENT = "11111111-2222-4333-8444-555555555555";
const V = "0123456789abcdef";

function upstream(type: string, cache: string): { fetch: FetchImage; calls: [string, string | undefined][] } {
  const calls: [string, string | undefined][] = [];
  return {
    calls,
    fetch: async (path, v) => {
      calls.push([path, v]);
      return new Response("img", { headers: { "content-type": type, "cache-control": cache } });
    },
  };
}

function failing(status: number): FetchImage {
  return async () => {
    throw new ApiError(status, "x");
  };
}

test("a versioned image the API calls immutable is passed on immutable, with nosniff", async () => {
  const { fetch, calls } = upstream("image/png", IMMUTABLE);
  const response = await proxyBranding(fetch, EVENT.toUpperCase(), "logo", V);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), IMMUTABLE);
  // Must equal the API's header byte for byte, or the proxy silently falls back to SHORT.
  assert.equal(IMMUTABLE, "public, max-age=31536000, s-maxage=86400, immutable");
  assert.equal(response.headers.get("content-type"), "image/png");
  assert.equal(response.headers.get("x-content-type-options"), "nosniff");
  assert.equal(await response.text(), "img");
  assert.deepEqual(calls, [[`/v1/events/${EVENT}/branding/logo`, V]]);
});

test("without a valid version, or when the API says short, the cache is short", async () => {
  for (const [v, cache] of [[null, IMMUTABLE], ["not-a-version", IMMUTABLE], [V, SHORT]] as const) {
    const { fetch, calls } = upstream("image/jpeg", cache);
    const response = await proxyBranding(fetch, EVENT, "cover", v);
    assert.equal(response.headers.get("cache-control"), SHORT);
    assert.equal(calls[0]?.[1], v === V ? V : undefined);
  }
});

test("a malformed id or kind is the same 404 as a missing image, without calling the API", async () => {
  const { fetch, calls } = upstream("image/png", IMMUTABLE);
  const answers = [
    await proxyBranding(fetch, "../admin", "logo", null),
    await proxyBranding(fetch, EVENT, "banner", null),
    await proxyBranding(failing(404), EVENT, "logo", null),
    await proxyBranding(failing(422), EVENT, "logo", null),
  ];
  assert.equal(calls.length, 0);
  for (const response of answers) {
    assert.equal(response.status, 404);
    assert.equal(response.headers.get("cache-control"), MISSING);
    assert.equal(await response.text(), "");
  }
});

test("a storage outage is a 503 that is never cached", async () => {
  const response = await proxyBranding(failing(503), EVENT, "logo", V);
  assert.equal(response.status, 503);
  assert.equal(response.headers.get("cache-control"), "no-store");
});

test("any other server failure is a 502 that is never cached", async () => {
  for (const status of [500, 502, 504]) {
    const response = await proxyBranding(failing(status), EVENT, "logo", V);
    assert.equal(response.status, 502);
    assert.equal(response.headers.get("cache-control"), "no-store");
  }
});

test("an unexpected content type is refused, uncached", async () => {
  const { fetch } = upstream("text/html", IMMUTABLE);
  const response = await proxyBranding(fetch, EVENT, "logo", V);
  assert.equal(response.status, 502);
  assert.equal(response.headers.get("cache-control"), "no-store");
});

test("other failures are not swallowed", async () => {
  await assert.rejects(
    proxyBranding(async () => { throw new TypeError("boom"); }, EVENT, "logo", null),
    TypeError,
  );
});
