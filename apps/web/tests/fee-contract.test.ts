import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { FeeContractDetails, FeeContractLoading } from "../src/app/dashboard/admin/FeeContractDetails.tsx";
import { ApiError, createApiClient } from "../src/lib/api-client.ts";
import { loadFeeContract, type FeeContractState } from "../src/lib/fee-contract.ts";
import { readFlash, withFlash } from "../src/lib/notices.ts";
import type { AdminSavedFeeContract } from "../src/lib/types.ts";

const org = "10000000-0000-4000-8000-000000000001";
const event = "13000000-0000-4000-8000-000000000001";
const other = "10000000-0000-4000-8000-000000000002";
// Inspect the actual Server Component's React tree, including accessibility props.
function render(state: FeeContractState): string {
  return JSON.stringify(FeeContractDetails({ state }));
}
const contract: AdminSavedFeeContract = {
  feeContractId: "15000000-0000-4000-8000-000000000001", organizationId: org, eventId: event,
  participantTierLimit: 1000, registeredParticipantCount: 500,
  fixedFeeMinor: "9223372036854775807", includedUniquePhotoCount: 20,
  perExtraPhotoMinor: "9007199254740993", currency: "PKR", status: "draft", acceptedAt: null,
};

function client(status = 200, body: unknown = contract) {
  const calls: { url: string; init: RequestInit }[] = [];
  const api = createApiClient({ baseUrl: "https://api.example.invalid", token: "synthetic-test-token",
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return Response.json(body, { status });
    },
  });
  return { api, calls };
}

describe("saved fee contract", () => {
  it("retrieves the saved pair and success notice from the post-save redirect", async () => {
    const target = new URL(withFlash(
      `/dashboard/admin?organizationId=${org}&eventId=${event}`, { notice: "saved" },
    ), "https://dashboard.example.invalid");
    const params = Object.fromEntries(target.searchParams);
    assert.equal(readFlash(params).notice, "Saved.");
    const { api, calls } = client();
    assert.deepEqual(await loadFeeContract(api, true, params.organizationId, params.eventId),
      { kind: "found", contract });
    assert.equal(calls.length, 1);
    assert.equal(calls[0]?.url,
      `https://api.example.invalid/v1/admin/organizations/${org}/events/${event}/fee-contract`);
  });

  it("requests only the explicit pair as authenticated staff without caching", async () => {
    const { api, calls } = client();
    assert.deepEqual(await loadFeeContract(api, true, org, event), { kind: "found", contract });
    assert.equal(calls.length, 1);
    const call = calls[0];
    assert.ok(call);
    assert.equal(call.url, `https://api.example.invalid/v1/admin/organizations/${org}/events/${event}/fee-contract`);
    assert.equal(call.init.method, "GET");
    assert.equal(call.init.cache, "no-store");
    assert.equal(new Headers(call.init.headers).get("Authorization"), "Bearer synthetic-test-token");
  });

  it("denies non-admin viewers before requesting contract data", async () => {
    const { api, calls } = client();
    await assert.rejects(loadFeeContract(api, false, org, event), (e: unknown) => e instanceof ApiError && e.status === 403);
    assert.equal(calls.length, 0);
  });

  it("validates selectors without API calls", async () => {
    const { api, calls } = client();
    assert.deepEqual(await loadFeeContract(api, true, undefined, undefined), { kind: "initial" });
    for (const [o, e] of [[org, undefined], [org, "../other"], [[org, other], event], ["bad", event]]) {
      assert.deepEqual(await loadFeeContract(api, true, o, e), { kind: "invalid" });
    }
    assert.equal(calls.length, 0);
  });

  it("rejects data returned for a different organization or event", async () => {
    for (const body of [{ ...contract, organizationId: other }, { ...contract, eventId: other }]) {
      assert.deepEqual(await loadFeeContract(client(200, body).api, true, org, event), { kind: "error" });
    }
  });

  it("propagates expired or revoked access for the page guards", async () => {
    for (const status of [401, 403]) {
      await assert.rejects(loadFeeContract(client(status, {}).api, true, org, event),
        (e: unknown) => e instanceof ApiError && e.status === status);
    }
  });

  it("maps missing contracts and unavailable services to safe states", async () => {
    assert.deepEqual(await loadFeeContract(client(404, {}).api, true, org, event), { kind: "empty" });
    const state = await loadFeeContract(client(503, { detail: "private SQL error" }).api, true, org, event);
    assert.deepEqual(state, { kind: "error" });
    assert.doesNotMatch(render(state), /SQL/);
  });

  it("renders all details and supported statuses with exact amounts", () => {
    for (const status of ["draft", "accepted", "billed", "closed"] as const) {
      const state: FeeContractState = { kind: "found", contract: { ...contract, status } };
      const html = render(state);
      for (const value of ["1000", "500", "20", contract.fixedFeeMinor, contract.perExtraPhotoMinor, "PKR", status.charAt(0).toUpperCase() + status.slice(1), "Not recorded"]) {
        assert.ok(html.includes(value), value);
      }
      assert.match(html, /Registered participants \(contract\)/);
      assert.match(html, /minor units/);
    }
    const html = render({ kind: "found", contract: { ...contract, status: "accepted", acceptedAt: "2026-11-18T00:00:00Z" } });
    assert.match(html, /2026-11-18T00:00:00Z/);
  });

  it("renders clear loading, empty, validation and retry states", () => {
    assert.match(JSON.stringify(FeeContractLoading()), /"role":"status".*Loading saved/);
    for (const [kind, expected] of [
      ["initial", /Choose an organization/], ["empty", /No saved fee contract/],
      ["invalid", /"role":"alert".*Enter a valid/], ["error", /"role":"alert".*Try viewing it again/],
    ] as const) {
      assert.match(render({ kind }), expected);
    }
  });
});
