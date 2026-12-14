import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ApiError, createApiClient, type FetchLike } from "../src/lib/api-client.ts";
import { readConfig } from "../src/lib/config.ts";
import { directoryHref, directoryQuery, parseDirectorySearch } from "../src/lib/directory.ts";
import { FormError, currency, integer, localDateTime, slug, toLocalInput } from "../src/lib/forms.ts";
import { errorCodeFor, readFlash, withFlash } from "../src/lib/notices.ts";
import { loadViewer } from "../src/lib/viewer.ts";

interface Call { url: string; init: RequestInit }

function stub(responder: (url: string) => Response) {
  const calls: Call[] = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return responder(url);
  };
  return { calls, fetchImpl };
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const problem = (status: number, code: string) =>
  new Response(JSON.stringify({ status, code, title: "x", requestId: "r" }), { status });

describe("API client", () => {
  it("attaches the bearer token server-side and disables caching and redirects", async () => {
    const { calls, fetchImpl } = stub(() => json({ items: [] }));
    const client = createApiClient({ baseUrl: "http://api.internal/", token: "synthetic-token", fetchImpl });
    await client.get("/v1/organizer/organizations", { cursor: undefined, organizationId: "a" });
    const call = calls[0]!;
    assert.equal(call.url, "http://api.internal/v1/organizer/organizations?organizationId=a");
    assert.equal(new Headers(call.init.headers).get("authorization"), "Bearer synthetic-token");
    assert.equal(call.init.cache, "no-store");
    assert.equal(call.init.redirect, "error");
  });

  it("public client sends no Authorization header", async () => {
    const { calls, fetchImpl } = stub(() => json({ items: [] }));
    await createApiClient({ baseUrl: "http://api.internal", fetchImpl }).get("/v1/events");
    assert.equal(new Headers(calls[0]!.init.headers).has("authorization"), false);
  });

  it("refuses malformed paths before any request", async () => {
    const { calls, fetchImpl } = stub(() => json({}));
    const client = createApiClient({ baseUrl: "http://api.internal", fetchImpl });
    for (const path of ["/v1/../admin", "//evil.example/v1", "/v2/x", "/v1/a?b=c", "https://evil.example/v1/x"]) {
      await assert.rejects(client.get(path), /malformed/);
    }
    assert.equal(calls.length, 0);
  });

  it("allows underscores in enum path segments", async () => {
    const { calls, fetchImpl } = stub(() => json({}));
    const client = createApiClient({ baseUrl: "http://api.internal", fetchImpl });
    await client.get("/v1/organizer/events/e/photos/p/variants/watermarked_preview/url");
    assert.equal(calls.length, 1);
  });

  it("keeps only status and a safe code from error bodies", async () => {
    const leaky = new Response(JSON.stringify({ code: "SELECT * FROM secrets", detail: "row data" }), { status: 409 });
    const client = createApiClient({ baseUrl: "http://api.internal", fetchImpl: async () => leaky });
    const error = await client.get("/v1/events").catch((e: unknown) => e);
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 409);
    assert.equal(error.code, "unknown_error");
    assert.ok(!error.message.includes("row data"));
  });

  it("reports an unreachable API as 503 without the URL", async () => {
    const client = createApiClient({
      baseUrl: "http://api.internal",
      fetchImpl: async () => { throw new Error("connect ECONNREFUSED http://api.internal"); },
    });
    const error = await client.get("/v1/events").catch((e: unknown) => e);
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 503);
    assert.ok(!error.message.includes("api.internal"));
  });

  it("sends raw CSV bodies with their content type", async () => {
    const { calls, fetchImpl } = stub(() => json({ id: "x" }, 201));
    const client = createApiClient({ baseUrl: "http://api.internal", token: "t", fetchImpl });
    await client.send("POST", "/v1/organizer/events/e/registrations/imports", {
      raw: { data: "bib,email,status\n", contentType: "text/csv" },
    });
    assert.equal(new Headers(calls[0]!.init.headers).get("content-type"), "text/csv");
  });

  it("encodes query values on a send and skips empty ones", async () => {
    const { calls, fetchImpl } = stub(() => json({ id: "x" }));
    const client = createApiClient({ baseUrl: "http://api.internal", token: "t", fetchImpl });
    await client.send("POST", "/v1/organizer/events/e/status", { query: { a: "x&y=z", b: undefined } });
    assert.equal(calls[0]!.url, "http://api.internal/v1/organizer/events/e/status?a=x%26y%3Dz");
    assert.equal(calls[0]!.init.method, "POST");
  });
});

describe("viewer", () => {
  const answer = (platformAdmin: unknown) => ({
    platformAdmin,
    organizations: [
      { organizationId: "a", organizationName: "Synthetic A", role: "photographer" },
      { organizationId: "b", organizationName: "Synthetic B", role: "unknown-role" },
    ],
  });
  const load = (fetchImpl: FetchLike) => loadViewer(createApiClient({ baseUrl: "http://api.internal", token: "t", fetchImpl }));

  it("loads memberships and platform-admin status in one call (P6-014)", async () => {
    const { calls, fetchImpl } = stub(() => json(answer(false)));
    const viewer = await load(fetchImpl);
    assert.deepEqual(calls.map((call) => [call.init.method, call.url]), [["GET", "http://api.internal/v1/organizer/viewer"]]);
    assert.equal(viewer.platformAdmin, false);
    assert.deepEqual(viewer.organizations, [{ id: "a", name: "Synthetic A", role: "photographer" }]);
  });

  it("detects platform admins, and treats anything but true as not one", async () => {
    for (const [value, expected] of [[true, true], [false, false], ["true", false], [1, false], [null, false], [undefined, false]] as const) {
      const { fetchImpl } = stub(() => json(answer(value)));
      assert.equal((await load(fetchImpl)).platformAdmin, expected, String(value));
    }
  });

  it("treats a missing membership list as no memberships", async () => {
    const { fetchImpl } = stub(() => json({ platformAdmin: true }));
    assert.deepEqual(await load(fetchImpl), { platformAdmin: true, organizations: [] });
  });

  it("propagates a 401 so the session ends", async () => {
    const { fetchImpl } = stub(() => problem(401, "invalid_identity"));
    await assert.rejects(load(fetchImpl), (e: unknown) => e instanceof ApiError && e.status === 401);
  });

  it("propagates a busy or unavailable API instead of guessing roles", async () => {
    const { fetchImpl } = stub(() => problem(503, "unavailable"));
    await assert.rejects(load(fetchImpl), (e: unknown) => e instanceof ApiError && e.status === 503);
  });
});

describe("public directory search", () => {
  it("validates untrusted parameters", () => {
    const search = parseDirectorySearch({ name: `  ${"x".repeat(150)} `, from: "2026-02-30", before: "2026-12-01", cursor: "a b" });
    assert.equal(search.name.length, 100);
    assert.equal(search.from, "");
    assert.equal(search.before, "2026-12-01");
    assert.equal(search.cursor, "");
  });

  it("maps dates to UTC day bounds and builds links", () => {
    const search = parseDirectorySearch({ name: "lahore", from: "2026-11-01", cursor: "abc_-1" });
    assert.deepEqual(directoryQuery(search), {
      name: "lahore", startsFrom: "2026-11-01T00:00:00Z", startsBefore: undefined, cursor: "abc_-1",
    });
    assert.equal(directoryHref(search, "next"), "/?name=lahore&from=2026-11-01&cursor=next");
  });
});

describe("forms and flash", () => {
  const form = (entries: Record<string, string>) => {
    const data = new FormData();
    for (const [k, v] of Object.entries(entries)) data.set(k, v);
    return data;
  };

  it("parses slugs, integers and currencies strictly", () => {
    assert.equal(slug(form({ s: "Race-2026" }), "s"), "race-2026");
    assert.throws(() => slug(form({ s: "race--x" }), "s"), FormError);
    assert.throws(() => integer(form({ n: "1.5" }), "n", 0, 10), FormError);
    assert.throws(() => integer(form({ n: "11" }), "n", 0, 10), FormError);
    assert.equal(currency(form({ c: "pkr" }), "c"), "PKR");
  });

  it("converts event-local times to instants and back", () => {
    const iso = localDateTime(form({ t: "2026-12-06T06:30" }), "t", "Asia/Karachi");
    assert.equal(iso, "2026-12-06T01:30:00.000Z");
    assert.equal(toLocalInput(iso, "Asia/Karachi"), "2026-12-06T06:30");
    assert.equal(localDateTime(form({ t: "" }), "t", "Asia/Karachi"), null);
    assert.throws(() => localDateTime(form({ t: "2026-12-06T06:30" }), "t", "Not/AZone"), FormError);
  });

  it("only renders whitelisted flash codes", () => {
    assert.equal(readFlash({ notice: "<script>", error: "constructor" }).notice, null);
    assert.equal(readFlash({ error: "constructor" }).error, null);
    assert.ok(readFlash({ notice: "saved" }).notice);
    assert.equal(withFlash("/x", { error: "conflict" }), "/x?error=conflict");
    assert.equal(withFlash("/x?cursor=c#match-m", { notice: "match_reviewed" }), "/x?cursor=c&notice=match_reviewed#match-m");
    assert.equal(withFlash("/x#match-m", { notice: "match_reviewed" }), "/x?notice=match_reviewed#match-m");
    assert.equal(errorCodeFor(new ApiError(409, "resource_conflict"), "transition"), "transition");
    assert.equal(errorCodeFor(new Error("db detail")), "failed");
  });

  it("reads only http(s) URLs without credentials from the environment", () => {
    assert.deepEqual(readConfig({ MARATHON_API_BASE_URL: "http://127.0.0.1:8000/", MARATHON_WEB_ORIGIN: "https://dash.example.invalid/path" }),
      { apiBaseUrl: "http://127.0.0.1:8000", webOrigin: "https://dash.example.invalid" });
    assert.deepEqual(readConfig({ MARATHON_API_BASE_URL: "http://u:p@x.invalid", MARATHON_WEB_ORIGIN: "ftp://x" }),
      { apiBaseUrl: null, webOrigin: null });
  });
});
