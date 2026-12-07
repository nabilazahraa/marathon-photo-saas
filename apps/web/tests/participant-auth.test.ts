import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { FetchLike } from "../src/lib/api-client.ts";
import {
  clientSourceFrom,
  consumeSignInCode,
  loadParticipant,
  normalizeCode,
  packChallenge,
  participantCookiePolicy,
  requestSignInCode,
  sessionFromSetCookie,
  signOutParticipant,
  unpackChallenge,
  type ParticipantApi,
} from "../src/lib/participant-auth.ts";

const EVENT = "13000000-0000-4000-8000-000000000001";
const HANDLE = "h1.local.eyJhIjoiYiJ9.c2VjcmV0c2VjcmV0.c2lnbmF0dXJl";
const SESSION = "v1.local.eyJhIjoiYiJ9.c2VjcmV0c2VjcmV0.c2lnbmF0dXJl";

interface Call { url: string; init: RequestInit }

function api(responder: (url: string) => Response | Promise<Response>) {
  const calls: Call[] = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return responder(url);
  };
  const config: ParticipantApi = { baseUrl: "http://api.internal/", webOrigin: "https://web.invalid", fetchImpl };
  return { calls, config };
}

const header = (call: Call, name: string) => new Headers(call.init.headers).get(name);

describe("participant code request", () => {
  it("posts event, bib and email with the web Origin and keeps the handle", async () => {
    const { calls, config } = api(() => new Response(JSON.stringify({ challenge: HANDLE, message: "m" }), { status: 202 }));
    const outcome = await requestSignInCode(config, { eventId: EVENT, bibNumber: "0001", email: "runner@example.invalid" });
    assert.deepEqual(outcome, { ok: true, handle: HANDLE });
    const call = calls[0]!;
    assert.equal(call.url, "http://api.internal/v1/participant/auth/challenges");
    assert.equal(call.init.method, "POST");
    assert.equal(header(call, "origin"), "https://web.invalid");
    assert.equal(header(call, "cookie"), null);
    assert.equal(call.init.redirect, "error");
    assert.equal(call.init.cache, "no-store");
    assert.deepEqual(JSON.parse(String(call.init.body)), {
      eventId: EVENT,
      bibNumber: "0001",
      registeredEmail: "runner@example.invalid",
    });
  });

  it("maps failures to fixed outcomes and never calls with a malformed event", async () => {
    for (const [status, reason] of [[429, "rate_limited"], [422, "invalid"], [503, "unavailable"], [403, "unavailable"]] as const) {
      const { config } = api(() => new Response("{}", { status }));
      assert.deepEqual(await requestSignInCode(config, { eventId: EVENT, bibNumber: "1", email: "a@b.invalid" }), { ok: false, reason });
    }
    const { calls, config } = api(() => new Response("{}", { status: 202 }));
    assert.deepEqual(await requestSignInCode(config, { eventId: "../x", bibNumber: "1", email: "a@b.invalid" }), { ok: false, reason: "invalid" });
    assert.equal(calls.length, 0);
    const odd = api(() => new Response(JSON.stringify({ challenge: "has spaces; and=more" }), { status: 202 }));
    assert.deepEqual(await requestSignInCode(odd.config, { eventId: EVENT, bibNumber: "1", email: "a@b.invalid" }), { ok: false, reason: "unavailable" });
    const down = api(() => { throw new Error("connection refused to http://api.internal"); });
    assert.deepEqual(await requestSignInCode(down.config, { eventId: EVENT, bibNumber: "1", email: "a@b.invalid" }), { ok: false, reason: "unavailable" });
  });
});

describe("participant code submission", () => {
  it("submits handle and code and returns the API session from Set-Cookie", async () => {
    const { calls, config } = api(() => new Response(null, {
      status: 204,
      headers: { "set-cookie": `participant_session=${SESSION}; HttpOnly; Max-Age=7200; Path=/v1/participant; SameSite=strict; Secure` },
    }));
    assert.deepEqual(await consumeSignInCode(config, HANDLE, "012345"), { ok: true, session: SESSION, maxAgeSeconds: 7200 });
    assert.equal(header(calls[0]!, "origin"), "https://web.invalid");
    assert.deepEqual(JSON.parse(String(calls[0]!.init.body)), { challenge: HANDLE, code: "012345" });
  });

  it("refuses bad input locally and maps API refusals", async () => {
    const { calls, config } = api(() => new Response(null, { status: 401 }));
    assert.deepEqual(await consumeSignInCode(config, HANDLE, "12345"), { ok: false, reason: "refused" });
    assert.deepEqual(await consumeSignInCode(config, "bad handle", "123456"), { ok: false, reason: "refused" });
    assert.equal(calls.length, 0);
    assert.deepEqual(await consumeSignInCode(config, HANDLE, "123456"), { ok: false, reason: "refused" });
    const limited = api(() => new Response(null, { status: 429 }));
    assert.deepEqual(await consumeSignInCode(limited.config, HANDLE, "123456"), { ok: false, reason: "rate_limited" });
    const noCookie = api(() => new Response(null, { status: 204 }));
    assert.deepEqual(await consumeSignInCode(noCookie.config, HANDLE, "123456"), { ok: false, reason: "unavailable" });
  });

  it("reads only the participant_session cookie and rejects unsafe values", () => {
    const headers = new Headers();
    headers.append("set-cookie", "other=1; Path=/");
    headers.append("set-cookie", `participant_session=${SESSION}; Max-Age=60`);
    assert.deepEqual(sessionFromSetCookie(headers), { session: SESSION, maxAgeSeconds: 60 });
    const unsafe = new Headers({ "set-cookie": "participant_session=a\\b; Max-Age=60" });
    assert.equal(sessionFromSetCookie(unsafe), null);
    const cleared = new Headers({ "set-cookie": `participant_session=${SESSION}; Max-Age=0` });
    assert.equal(sessionFromSetCookie(cleared), null);
  });

  it("normalizes typed codes", () => {
    assert.equal(normalizeCode(" 012 345 "), "012345");
    assert.equal(normalizeCode("012-345"), "012345");
    for (const value of ["01234", "0123456", "01234a", "٠١٢٣٤٥", null, 123456]) {
      assert.equal(normalizeCode(value), null);
    }
  });
});

describe("participant session", () => {
  it("forwards the session as the API cookie and treats 401 as signed out", async () => {
    const me = { eventId: EVENT, registrationId: "r", bibNumber: "0001", hasFaceEnrollment: false };
    const { calls, config } = api(() => new Response(JSON.stringify(me), { status: 200 }));
    assert.deepEqual(await loadParticipant(config, SESSION), me);
    assert.equal(header(calls[0]!, "cookie"), `participant_session=${SESSION}`);
    assert.equal(await loadParticipant(config, undefined), null);
    assert.equal(await loadParticipant(config, "x; admin=1"), null);
    assert.equal(calls.length, 1);
    const expired = api(() => new Response(null, { status: 401 }));
    assert.equal(await loadParticipant(expired.config, SESSION), null);
  });

  it("revokes on the server with Origin and session, and swallows failures", async () => {
    const { calls, config } = api(() => new Response(null, { status: 204 }));
    await signOutParticipant(config, SESSION);
    assert.equal(calls[0]!.url, "http://api.internal/v1/participant/auth/logout");
    assert.equal(header(calls[0]!, "origin"), "https://web.invalid");
    assert.equal(header(calls[0]!, "cookie"), `participant_session=${SESSION}`);
    const down = api(() => { throw new Error("down"); });
    await signOutParticipant(down.config, SESSION);
  });

  it("uses __Host- Strict cookies except on local HTTP development", () => {
    const hosted = participantCookiePolicy({ MARATHON_WEB_ORIGIN: "https://photos.invalid", MARATHON_ENVIRONMENT: "production" });
    assert.equal(hosted.sessionName, "__Host-mp_participant");
    assert.deepEqual(hosted.options, { httpOnly: true, secure: true, sameSite: "strict", path: "/" });
    const local = participantCookiePolicy({ MARATHON_WEB_ORIGIN: "http://localhost:3000", MARATHON_ENVIRONMENT: "development" });
    assert.equal(local.sessionName, "mp_participant_local");
    assert.equal(local.options.secure, false);
    const notLocal = participantCookiePolicy({ MARATHON_WEB_ORIGIN: "http://photos.invalid", MARATHON_ENVIRONMENT: "development" });
    assert.equal(notLocal.options.secure, true);
  });
});

describe("participant source forwarding", () => {
  it("takes the entry the trusted proxy appended, never client-supplied ones", () => {
    assert.equal(clientSourceFrom("203.0.113.9, 198.51.100.7", 1), "198.51.100.7");
    assert.equal(clientSourceFrom("203.0.113.9, 198.51.100.7, 10.0.0.2", 2), "198.51.100.7");
    assert.equal(clientSourceFrom("2001:db8::1", 1), "2001:db8::1");
    for (const [header, hops] of [[null, 1], ["", 1], ["1.2.3.4", 2], ["evil value", 1], ["1.2.3.4", 0], ["1.2.3.4", 1.5]] as const) {
      assert.equal(clientSourceFrom(header, hops), null);
    }
  });

  it("sends the source only together with the proxy secret", async () => {
    const withSecret = api(() => new Response(JSON.stringify({ challenge: HANDLE }), { status: 202 }));
    withSecret.config.proxySecret = "p".repeat(40);
    withSecret.config.clientSource = "198.51.100.7";
    await requestSignInCode(withSecret.config, { eventId: EVENT, bibNumber: "1", email: "a@b.invalid" });
    assert.equal(header(withSecret.calls[0]!, "x-marathon-proxy-secret"), "p".repeat(40));
    assert.equal(header(withSecret.calls[0]!, "x-marathon-client-source"), "198.51.100.7");
    const noSecret = api(() => new Response(JSON.stringify({ challenge: HANDLE }), { status: 202 }));
    noSecret.config.clientSource = "198.51.100.7";
    await requestSignInCode(noSecret.config, { eventId: EVENT, bibNumber: "1", email: "a@b.invalid" });
    assert.equal(header(noSecret.calls[0]!, "x-marathon-client-source"), null);
    assert.equal(header(noSecret.calls[0]!, "x-marathon-proxy-secret"), null);
    const badSource = api(() => new Response(JSON.stringify({ challenge: HANDLE }), { status: 202 }));
    badSource.config.proxySecret = "p".repeat(40);
    badSource.config.clientSource = "1.2.3.4\r\nX: y";
    await requestSignInCode(badSource.config, { eventId: EVENT, bibNumber: "1", email: "a@b.invalid" });
    // The secret still goes, without a source, so the API refuses loudly (503).
    assert.equal(header(badSource.calls[0]!, "x-marathon-proxy-secret"), "p".repeat(40));
    assert.equal(header(badSource.calls[0]!, "x-marathon-client-source"), null);
  });
});

describe("participant challenge cookie", () => {
  it("binds the handle to its event", () => {
    const other = "13000000-0000-4000-8000-000000000002";
    const value = packChallenge(EVENT, HANDLE);
    assert.equal(unpackChallenge(value, EVENT), HANDLE);
    assert.equal(unpackChallenge(value, EVENT.toUpperCase()), HANDLE);
    assert.equal(unpackChallenge(value, other), null);
    assert.equal(unpackChallenge(undefined, EVENT), null);
    assert.equal(unpackChallenge(`${EVENT}.bad handle`, EVENT), null);
  });
});
