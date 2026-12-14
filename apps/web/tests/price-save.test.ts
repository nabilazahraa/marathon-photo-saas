import assert from "node:assert/strict";
import test from "node:test";

import { ApiError } from "../src/lib/api-client.ts";
import { FormError } from "../src/lib/forms.ts";
import { savePrices, type PriceApi, type PriceBody } from "../src/lib/price-save.ts";

const API = "/v1/organizer/events/e";

function body(currency: string, offered = true): PriceBody {
  return {
    singlePhoto: offered ? { priceMinor: 50_000, currency } : null,
    allEventPhotos: null,
  };
}

/** Records every call; `fail` names the call (by index among PUTs) that throws. */
function fakeApi(
  payments: { enabled: boolean; currency: string | null; providerReady?: boolean },
  fail: number[] = [],
  failWith: () => Error = () => new Error("refused"),
) {
  const calls: string[] = [];
  let puts = 0;
  const api: PriceApi = {
    async get<T>(path: string) {
      calls.push(`GET ${path}`);
      return { eventId: "e", collectedBy: "platform", providerReady: true, ...payments } as T;
    },
    async send<T>(method: "PUT", path: string, opts: { body: unknown }) {
      calls.push(`${method} ${path} ${JSON.stringify(opts.body)}`);
      if (fail.includes(puts++)) throw failWith();
      return {} as T;
    },
  };
  return { api, calls };
}

const pricing = (currency: string) => `PUT ${API}/pricing ${JSON.stringify(body(currency))}`;
const off = `PUT ${API}/payments {"enabled":false}`;
const on = (currency: string) => `PUT ${API}/payments {"enabled":true,"currency":"${currency}"}`;

test("prices in the selling currency, or with selling off, are just saved", async () => {
  for (const payments of [
    { enabled: true, currency: "PKR" },
    { enabled: false, currency: "PKR" },
    { enabled: false, currency: null },
  ]) {
    const { api, calls } = fakeApi(payments);
    assert.equal(await savePrices(api, API, body(payments.enabled ? "PKR" : "USD"), payments.enabled ? "PKR" : "USD"), "saved");
    assert.deepEqual(calls.slice(1), [pricing(payments.enabled ? "PKR" : "USD")]);
  }
});

test("nothing for sale is saved without looking at selling", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR" });
  assert.equal(await savePrices(api, API, body("USD", false), "USD"), "saved");
  assert.equal(calls.length, 1);
  assert.match(calls[0]!, /\/pricing /);
});

test("a new currency while selling turns selling off, saves, and turns it on in that currency", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR" });
  assert.equal(await savePrices(api, API, body("USD"), "USD"), "currency_changed");
  assert.deepEqual(calls, [`GET ${API}/payments`, off, pricing("USD"), on("USD")]);
});

test("turning selling off failing changes nothing", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR" }, [0]);
  await assert.rejects(savePrices(api, API, body("USD"), "USD"), /refused/);
  assert.deepEqual(calls.slice(1), [off]);
});

test("prices refused: selling goes back on in the old currency and the error is reported", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR" }, [1]);
  await assert.rejects(savePrices(api, API, body("USD"), "USD"), /refused/);
  assert.deepEqual(calls.slice(1), [off, pricing("USD"), on("PKR")]);
});

test("prices refused and selling not restored says selling is off", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR" }, [1, 2]);
  await assert.rejects(savePrices(api, API, body("USD"), "USD"), (error: unknown) => {
    return error instanceof FormError && error.code === "prices_unsaved_selling_off";
  });
  assert.deepEqual(calls.slice(1), [off, pricing("USD"), on("PKR")]);
});

test("without payments set up, the switch does not start", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR", providerReady: false });
  await assert.rejects(savePrices(api, API, body("USD"), "USD"), (error: unknown) => {
    return error instanceof FormError && error.code === "currency_switch_unavailable";
  });
  assert.deepEqual(calls, [`GET ${API}/payments`]);
});

test("an expired sign-in during the switch is passed on, not turned into a save message", async () => {
  for (const fail of [[1, 2], [2]]) {
    const { api } = fakeApi({ enabled: true, currency: "PKR" }, fail, () => new ApiError(401, "unauthorized"));
    await assert.rejects(savePrices(api, API, body("USD"), "USD"), (error: unknown) => {
      return error instanceof ApiError && error.status === 401;
    });
  }
});

test("prices saved but selling not turned back on says so", async () => {
  const { api, calls } = fakeApi({ enabled: true, currency: "PKR" }, [2]);
  await assert.rejects(savePrices(api, API, body("USD"), "USD"), (error: unknown) => {
    return error instanceof FormError && error.code === "prices_saved_selling_off";
  });
  assert.deepEqual(calls.slice(1), [off, pricing("USD"), on("USD")]);
});
