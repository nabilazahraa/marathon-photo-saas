import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { browserUploadApi, putPart } from "../src/lib/upload-transport.ts";
import { UploadFailure } from "../src/lib/upload-contract.ts";
import { ETAG_VALUE } from "./fakes/fake-upload.ts";

const CHECKSUM = "n4bQgYhMfWWaL+qgxVrQFaO/TxsrC4Is0V1sFbDwCgg=";

class FakeXHR {
  static latest: FakeXHR;
  constructor() { FakeXHR.latest = this; }
  upload = { onprogress: null as ((event: { loaded: number; lengthComputable: boolean }) => void) | null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;
  method = ""; url = ""; withCredentials = true; timeout = 0; status = 200; body?: Blob; aborted = false;
  etag: string | null = ETAG_VALUE;
  open(method: string, url: string) { this.method = method; this.url = url; }
  send(body: Blob) { this.body = body; }
  abort() { this.aborted = true; this.onabort?.(); }
  getResponseHeader(header: string) { assert.equal(header, "ETag"); return this.etag; }
  headers: [string, string][] = [];
  // Only the signed checksum header may be attached; never authorization or cookies.
  setRequestHeader(name: string, value: string) { assert.equal(name, "x-amz-checksum-sha256"); this.headers.push([name, value]); }
}
function installXHR() {
  const previous = globalThis.XMLHttpRequest;
  globalThis.XMLHttpRequest = FakeXHR as unknown as typeof XMLHttpRequest;
  return () => { globalThis.XMLHttpRequest = previous; };
}
describe("direct storage transport", () => {
  it("PUTs only the requested slice, reports real bytes, and preserves quoted ETags", async () => {
    const reset = installXHR();
    try {
      const progress: number[] = []; const blob = new Blob([new Uint8Array(12)]).slice(2, 9);
      const job = putPart("https://storage.example.invalid/part?temporary=capability", blob, new AbortController().signal, loaded => progress.push(loaded), CHECKSUM);
      const xhr = FakeXHR.latest;
      assert.equal(xhr.method, "PUT"); assert.equal(xhr.withCredentials, false); assert.deepEqual(xhr.headers, [["x-amz-checksum-sha256", CHECKSUM]]); assert.equal(xhr.body, blob); assert.equal(xhr.timeout, 120_000);
      xhr.upload.onprogress?.({ loaded: 3, lengthComputable: true }); assert.deepEqual(progress, [3]);
      xhr.onload?.(); assert.equal(await job, ETAG_VALUE); assert.equal(xhr.onload, null); assert.equal(xhr.upload.onprogress, null);
    } finally { reset(); }
  });
  for (const etag of [null, "", "not-an-etag", "a".repeat(64)]) it(`fails safely on unreadable/invalid ETag ${String(etag)}`, async () => {
    const reset = installXHR();
    try {
      const job = putPart("https://storage.example.invalid/x", new Blob(["synthetic"]), new AbortController().signal, () => {}, CHECKSUM);
      FakeXHR.latest.etag = etag; FakeXHR.latest.onload?.();
      await assert.rejects(job, (e: unknown) => e instanceof UploadFailure && e.code === "etag" && !e.message.includes("https:"));
    } finally { reset(); }
  });
  for (const status of [0, 403, 500]) it(`sanitizes failed or expired storage response ${status}`, async () => {
    const reset = installXHR();
    try {
      const job = putPart("https://storage.example.invalid/x?temporary=capability", new Blob(["synthetic"]), new AbortController().signal, () => {}, CHECKSUM);
      FakeXHR.latest.status = status; FakeXHR.latest.onload?.(); await assert.rejects(job, (e: unknown) => e instanceof UploadFailure && e.code === "storage" && !e.message.includes("capability"));
    } finally { reset(); }
  });
  for (const event of ["onerror", "ontimeout"] as const) it(`does not expose diagnostics on ${event}`, async () => {
    const reset = installXHR();
    try {
      const job = putPart("https://storage.example.invalid/x", new Blob(["synthetic"]), new AbortController().signal, () => {}, CHECKSUM);
      FakeXHR.latest[event]?.(); await assert.rejects(job, UploadFailure);
    } finally { reset(); }
  });
  it("cancels the active XHR and removes event listeners", async () => {
    const reset = installXHR();
    try {
      const controller = new AbortController();
      const job = putPart("https://storage.example.invalid/x", new Blob(["synthetic"]), controller.signal, () => {}, CHECKSUM);
      controller.abort(); await assert.rejects(job, (e: unknown) => e instanceof DOMException && e.name === "AbortError"); assert.equal(FakeXHR.latest.aborted, true); assert.equal(FakeXHR.latest.onload, null);
    } finally { reset(); }
  });
  it("does not start a PUT for an already cancelled signal", async () => {
    const reset = installXHR();
    try {
      const controller = new AbortController(); controller.abort();
      await assert.rejects(putPart("https://storage.example.invalid/x", new Blob(["synthetic"]), controller.signal, () => {}, CHECKSUM)); assert.equal(FakeXHR.latest.body, undefined);
    } finally { reset(); }
  });
});

describe("browser metadata transport", () => {
  it("sends JSON metadata to the same-origin control endpoint without a bearer token", async () => {
    const previous = globalThis.fetch;
    try {
      globalThis.fetch = async (url, init) => {
        assert.equal(url, "/dashboard/control"); assert.equal(init?.method, "POST"); assert.equal(init?.credentials, "same-origin"); assert.equal(init?.cache, "no-store"); assert.equal(init?.redirect, "error");
        assert.equal(new Headers(init?.headers).has("authorization"), false); assert.equal(new Headers(init?.headers).get("content-type"), "application/json"); assert.deepEqual(JSON.parse(String(init?.body)), { operation: "window" });
        return Response.json({ isOpen: true });
      };
      assert.deepEqual(await browserUploadApi("/dashboard/control")({ operation: "window" }), { isOpen: true });
    } finally { globalThis.fetch = previous; }
  });
  for (const status of [401, 403, 404, 409, 422, 503]) it(`sanitizes metadata response ${status}`, async () => {
    const previous = globalThis.fetch;
    try {
      globalThis.fetch = async () => Response.json({ detail: "sensitive upstream diagnostics", token: "synthetic" }, { status });
      await assert.rejects(browserUploadApi("/dashboard/control")({ operation: "window" }), (e: unknown) => e instanceof UploadFailure && !e.message.includes("diagnostics") && !e.message.includes("synthetic"));
    } finally { globalThis.fetch = previous; }
  });
  it("sanitizes rejected fetch errors containing temporary storage URLs", async () => {
    const previous = globalThis.fetch;
    try {
      globalThis.fetch = async () => { throw new Error("https://storage.example.invalid/x?temporary=capability"); };
      await assert.rejects(browserUploadApi("/dashboard/control")({ operation: "window" }), (e: unknown) => e instanceof UploadFailure && !e.message.includes("capability"));
    } finally { globalThis.fetch = previous; }
  });
});
