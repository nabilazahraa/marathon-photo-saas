import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  FaceApiError,
  MAX_SELFIE_BYTES,
  createFaceClient,
  faceStage,
  failureFor,
  parseAgreedKinds,
  parseConsentAction,
  parseConsentKind,
  parsePolicyVersion,
  readFaceFlash,
  type ConsentKind,
  type ConsentsView,
  type FetchLike,
  consentsBeforeSelfie,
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

function consents(granted: ConsentKind[], available = true): ConsentsView {
  return {
    currentPolicyVersion: "face-2026-12-07",
    faceSearchAvailable: available,
    consents: (["face_enrollment", "face_search"] as const).map((kind) => ({
      consentKind: kind,
      action: granted.includes(kind) ? "granted" : null,
      policyVersion: null,
      recordedAt: null,
    })),
  };
}

describe("selfie page stages", () => {
  it("asks for every missing consent before the selfie", () => {
    assert.deepEqual(faceStage(consents([]), "none"), { stage: "agree", missing: ["face_enrollment", "face_search"] });
    assert.deepEqual(faceStage(consents(["face_enrollment"]), "none"), { stage: "agree", missing: ["face_search"] });
    assert.deepEqual(faceStage(consents(["face_search"]), "none"), { stage: "agree", missing: ["face_enrollment"] });
  });

  it("treats a withdrawn consent as missing", () => {
    const view = consents(["face_enrollment", "face_search"]);
    view.consents[1]!.action = "withdrawn";
    assert.deepEqual(faceStage(view, "none"), { stage: "agree", missing: ["face_search"] });
  });

  it("offers the selfie only with both consents, and search only once enrolled", () => {
    const both = consents(["face_enrollment", "face_search"]);
    assert.deepEqual(faceStage(both, "none"), { stage: "selfie" });
    assert.deepEqual(faceStage(both, "pending"), { stage: "enrolling" });
    assert.deepEqual(faceStage(both, "active"), { stage: "ready" });
    assert.deepEqual(faceStage(consents(["face_enrollment"]), "active"), { stage: "agree", missing: ["face_search"] });
  });

  it("offers nothing when the event has no face search or the enrollment is closed", () => {
    assert.deepEqual(faceStage(consents(["face_enrollment", "face_search"], false), "active"), { stage: "unavailable" });
    for (const status of ["revoked", "deletion_pending", "deleted"] as const) {
      assert.deepEqual(faceStage(consents(["face_enrollment", "face_search"]), status), { stage: "closed" });
    }
  });

  it("grants only ticked, known consents, in ledger order", () => {
    assert.deepEqual(parseAgreedKinds(["face_search", "face_enrollment"]), ["face_enrollment", "face_search"]);
    assert.deepEqual(parseAgreedKinds(["face_search"]), ["face_search"]);
    assert.deepEqual(parseAgreedKinds(["face_search", "face_search"]), ["face_search"]);
    assert.equal(parseAgreedKinds([]), null);
    assert.equal(parseAgreedKinds(["face_search", "communications"]), null);
    assert.equal(parseAgreedKinds(["on"]), null);
    assert.equal(parseAgreedKinds(["face_search", "face_search", "face_search"]), null);
    assert.equal(parseAgreedKinds([new Blob([])]), null);
  });

  it("covers the remaining stage combinations", () => {
    assert.deepEqual(faceStage(consents([], false), "none"), { stage: "unavailable" });
    assert.deepEqual(faceStage(consents(["face_search"]), "active"), { stage: "ready" });
    assert.deepEqual(faceStage(consents([]), "pending"), { stage: "enrolling" });
    assert.deepEqual(faceStage(consents([]), "deleted"), { stage: "closed" });
  });

  it("reads only a short plain attempt value", () => {
    assert.equal(readFaceFlash({ e: "selfie_face_required", a: "mb3k2x9q" }).attempt, "mb3k2x9q");
    assert.equal(readFaceFlash({ a: "<script>" }).attempt, null);
    assert.equal(readFaceFlash({ a: "abcdefghijklmnop" }).attempt, null);
    assert.equal(readFaceFlash({ a: ["a", "b"] }).attempt, null);
    assert.equal(readFaceFlash({}).attempt, null);
  });

  it("has a fixed message for an unticked agreement", () => {
    assert.match(readFaceFlash({ e: "consent_unticked" }).error ?? "", /Tick/);
  });
});

describe("consents before a selfie (P4-010)", () => {
  const view = (...granted: string[]) => ({
    currentPolicyVersion: "v1",
    faceSearchAvailable: true,
    consents: ["face_enrollment", "face_search"].map((consentKind) => ({
      consentKind,
      action: granted.includes(consentKind) ? "granted" : null,
      policyVersion: null,
      recordedAt: null,
    })),
  }) as unknown as Parameters<typeof consentsBeforeSelfie>[0];

  it("records both when both are ticked, in ledger order", () => {
    assert.deepEqual(consentsBeforeSelfie(view(), ["face_search", "face_enrollment"]), ["face_enrollment", "face_search"]);
  });

  it("refuses a selfie unless every missing consent is ticked", () => {
    assert.equal(consentsBeforeSelfie(view(), ["face_enrollment"]), null);
    assert.equal(consentsBeforeSelfie(view(), ["face_search"]), null);
    assert.equal(consentsBeforeSelfie(view(), []), null);
    assert.equal(consentsBeforeSelfie(view("face_enrollment"), []), null);
    assert.equal(consentsBeforeSelfie(view("face_enrollment"), ["face_enrollment"]), null);
  });

  it("records only what is missing, and nothing when both are granted", () => {
    assert.deepEqual(consentsBeforeSelfie(view("face_enrollment"), ["face_enrollment", "face_search"]), ["face_search"]);
    assert.deepEqual(consentsBeforeSelfie(view("face_enrollment", "face_search"), []), []);
  });

  it("refuses unknown or repeated values", () => {
    assert.equal(consentsBeforeSelfie(view(), ["face_enrollment", "face_search", "communications"]), null);
    assert.equal(consentsBeforeSelfie(view(), ["face_enrollment", "other"]), null);
  });
});
