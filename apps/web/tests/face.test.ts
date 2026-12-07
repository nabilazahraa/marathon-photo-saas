import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  FaceApiError,
  MAX_SELFIE_BYTES,
  createFaceClient,
  failureFor,
  parseConsentAction,
  parseConsentKind,
  parsePolicyVersion,
  readFaceFlash,
  type FetchLike,
} from "../src/lib/face.ts";

const TOKEN = "v1.local.synthetic-participant-token";
const ORIGIN = "https://web.example.invalid";

function stub(response: () => Response) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return response();
  };
  return { calls, client: createFaceClient({ baseUrl: "http://api.internal/", token: TOKEN, origin: ORIGIN, fetchImpl }) };
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("face client", () => {
  it("sends consent with origin and session cookie, no identity fields", async () => {
    const view = { currentPolicyVersion: "face-2026-12-07", faceSearchAvailable: true, consents: [] };
    const { calls, client } = stub(() => json(201, view));
    assert.deepEqual(await client.setConsent("face_search", "granted", "face-2026-12-07"), view);
    const call = calls[0];
    assert.ok(call);
    assert.equal(call.url, "http://api.internal/v1/participant/consents");
    const headers = call.init.headers as Record<string, string>;
    assert.equal(headers.Origin, ORIGIN);
    assert.equal(headers.Cookie, `participant_session=${TOKEN}`);
    assert.deepEqual(JSON.parse(String(call.init.body)), {
      consentKind: "face_search",
      action: "granted",
      policyVersion: "face-2026-12-07",
    });
  });

  it("posts the selfie bytes with their content type and checks size first", async () => {
    const { calls, client } = stub(() => json(201, { status: "active" }));
    assert.equal(await client.enroll(new Uint8Array([1, 2, 3]), "image/jpeg"), "active");
    assert.equal((calls[0]?.init.headers as Record<string, string>)["Content-Type"], "image/jpeg");
    await assert.rejects(client.enroll(new Uint8Array(MAX_SELFIE_BYTES + 1), "image/jpeg"), (e) => e instanceof FaceApiError && e.status === 413);
    await assert.rejects(client.enroll(new Uint8Array([1]), "image/gif"), (e) => e instanceof FaceApiError && e.status === 422);
    assert.equal(calls.length, 1);
  });

  it("keeps only known refusal reasons", async () => {
    const { client } = stub(() => json(409, { reason: "already_enrolled", detail: "x" }));
    await assert.rejects(client.enroll(new Uint8Array([1]), "image/png"), (e) => e instanceof FaceApiError && e.reason === "already_enrolled");
    const unknown = stub(() => json(409, { reason: "secret-face-id" })).client;
    await assert.rejects(unknown.search(), (e) => e instanceof FaceApiError && e.reason === null);
    const limited = stub(() => json(429, { reason: "rate_limited" })).client;
    await assert.rejects(limited.search(), (e) => e instanceof FaceApiError && e.reason === "rate_limited");
  });

  it("maps network failure to 503", async () => {
    const client = createFaceClient({
      baseUrl: "http://api.internal",
      token: TOKEN,
      origin: ORIGIN,
      fetchImpl: async () => {
        throw new Error("down");
      },
    });
    await assert.rejects(client.consents(), (e) => e instanceof FaceApiError && e.status === 503);
  });
});

describe("face flash and parsing", () => {
  it("maps failures to fixed codes", () => {
    assert.equal(failureFor(new FaceApiError(409, "consent_required")), "consent_required");
    assert.equal(failureFor(new FaceApiError(401, null)), "unauthenticated");
    assert.equal(failureFor(new FaceApiError(413, null)), "too_large");
    assert.equal(failureFor(new Error("other")), "unavailable");
  });

  it("renders only known notices, errors and bounded counts", () => {
    assert.deepEqual(readFaceFlash({ n: "searched", c: "3" }).count, 3);
    assert.equal(readFaceFlash({ n: "<script>" }).notice, null);
    assert.equal(readFaceFlash({ e: "nope" }).error, null);
    assert.equal(readFaceFlash({ e: "constructor" }).error, null);
    assert.equal(readFaceFlash({ e: "toString" }).error, null);
    assert.equal(readFaceFlash({ c: "1e9" }).count, null);
    assert.match(readFaceFlash({ e: "already_enrolled" }).error ?? "", /organizer/);
  });

  it("parses form fields strictly", () => {
    assert.equal(parseConsentKind("face_search"), "face_search");
    assert.equal(parseConsentKind("communications"), null);
    assert.equal(parseConsentAction("withdrawn"), "withdrawn");
    assert.equal(parsePolicyVersion("face 1"), null);
  });
});
