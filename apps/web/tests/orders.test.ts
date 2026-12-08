import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  OrderApiError,
  createOrdersClient,
  describeOrderError,
  failureFor,
  newOrderId,
  participantTokenFrom,
  safePaymentUrl,
  readOrderFlash,
  type FetchLike,
  type OrderList,
} from "../src/lib/orders.ts";

const TOKEN = "v1.local.synthetic-participant-token";
const ORDER = "30000000-0000-4000-8000-000000000001";
const PHOTO = "40000000-0000-4000-8000-000000000001";

function stub(response: () => Response) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return response();
  };
  return {
    calls,
    client: createOrdersClient({ baseUrl: "http://api.internal/", token: TOKEN, origin: "https://web.example.invalid", fetchImpl }),
  };
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const headers = (init: RequestInit) => init.headers as Record<string, string>;

describe("participant orders client", () => {
  it("sends the session cookie, origin and client order id server-side only", async () => {
    const { calls, client } = stub(() => json({ galleryMode: "paid", order: null, accessGranted: false, ownedPhotoOverlap: [], supersededOrderIds: [] }, 201));
    const orderId = newOrderId();
    assert.match(orderId, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    await client.create(orderId, [{ productKind: "single_photo", photoId: PHOTO }]);
    const { url, init } = calls[0]!;
    assert.equal(url, "http://api.internal/v1/participant/orders");
    assert.equal(init.method, "POST");
    assert.equal(headers(init).Cookie, `participant_session=${TOKEN}`);
    assert.equal(headers(init).Origin, "https://web.example.invalid");
    assert.equal(headers(init)["Idempotency-Key"], undefined);
    assert.equal(init.redirect, "error");
    assert.equal(init.cache, "no-store");
    assert.deepEqual(JSON.parse(String(init.body)), { orderId, items: [{ productKind: "single_photo", photoId: PHOTO }] });
  });

  it("reads only whitelisted reasons from conflicts and never echoes the body or token", async () => {
    const { client } = stub(() => json({ status: 409, code: "resource_conflict", reason: "already_owned", secret: TOKEN }, 409));
    const error = await client.checkout(ORDER).catch((e: unknown) => e);
    assert.ok(error instanceof OrderApiError);
    assert.equal(error.reason, "already_owned");
    assert.doesNotMatch(error.message, /synthetic|already|secret/);
    assert.equal(describeOrderError(error), "You already own this. It is in your downloads.");

    const forged = stub(() => json({ status: 409, reason: "<script>" }, 409));
    const unknown = await forged.client.checkout(ORDER).catch((e: unknown) => e);
    assert.ok(unknown instanceof OrderApiError && unknown.reason === null);
    assert.equal(failureFor(unknown), "failed");
  });

  it("refuses malformed ids and keys without calling the API", async () => {
    const { calls, client } = stub(() => json({}));
    await assert.rejects(client.checkout("../admin"), OrderApiError);
    await assert.rejects(client.get("not-a-uuid"), OrderApiError);
    await assert.rejects(client.create("short", [{ productKind: "all_event_photos" }]), OrderApiError);
    await assert.rejects(client.create(ORDER.replace("-4000-", "-1000-"), [{ productKind: "all_event_photos" }]), OrderApiError);
    assert.equal(calls.length, 0);
  });

  it("maps transport failures and statuses to fixed failures", async () => {
    const down = createOrdersClient({ baseUrl: "http://api.internal", token: TOKEN, origin: "https://w.invalid", fetchImpl: async () => { throw new Error(TOKEN); } });
    const error = await down.list().catch((e: unknown) => e);
    assert.ok(error instanceof OrderApiError && error.status === 503);
    assert.equal(failureFor(new OrderApiError(401, null)), "unauthenticated");
    assert.equal(failureFor(new OrderApiError(404, null)), "not_found");
  });

  it("finishes a test payment with the session cookie and origin", async () => {
    const { calls, client } = stub(() => json({ status: "processed", orderState: "paid" }));
    const orderId = newOrderId();
    assert.deepEqual(await client.testPayment(orderId, "succeeded"), { status: "processed", orderState: "paid" });
    assert.equal(calls[0]?.url, `http://api.internal/v1/participant/orders/${orderId}/test-payment`);
    assert.equal(calls[0]?.init.method, "POST");
    assert.equal(headers(calls[0]!.init).Origin, "https://web.example.invalid");
    assert.deepEqual(JSON.parse(String(calls[0]?.init.body)), { outcome: "succeeded" });
  });

  it("follows only https payment pages", () => {
    const base = { orderId: newOrderId(), state: "awaiting_payment" as const };
    assert.equal(safePaymentUrl({ ...base, paymentUrl: "https://pay.example.invalid/x" }), "https://pay.example.invalid/x");
    for (const paymentUrl of [null, undefined, "", "http://pay.example.invalid", "javascript:alert(1)", "not a url"]) {
      assert.equal(safePaymentUrl({ ...base, paymentUrl }), null);
    }
  });

  it("only shows fixed flash messages", () => {
    assert.deepEqual(readOrderFlash({ n: "created" }).notice, "Order created. Continue to payment when you are ready.");
    assert.equal(readOrderFlash({ e: "prepaid_gallery" }).error, "Photos for this event are prepaid. Access comes with your race voucher.");
    assert.match(readOrderFlash({ n: "created_replaced" }).notice ?? "", /replaces an earlier unpaid order/);
    assert.deepEqual(readOrderFlash({ n: "<b>hi</b>", e: "anything" }), { notice: null, error: null });
  });
});

function render(list: OrderList): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { OrdersView } from "./src/app/participant/orders/OrdersView.tsx";
    const list = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(OrdersView, { list, newOrderId: "50000000-0000-4000-8000-000000000001", buyPackage: "/buy", startCheckout: "/checkout", error: "Synthetic error" })));
  `, JSON.stringify(list)], { cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

const base: OrderList = {
  galleryMode: "paid",
  paymentsReady: true,
  ownsAllEventPhotos: false,
  prices: [
    { productKind: "all_event_photos", currency: "USD", priceMinor: "2500" },
    { productKind: "single_photo", currency: "USD", priceMinor: "500" },
  ],
  orders: [
    { id: ORDER, orderReference: "MP-0123456789ABCDEF", state: "pending", currency: "USD", totalMinor: "500", createdAt: "2026-12-07T10:00:00Z", paidAt: null, items: [{ id: ORDER, productKind: "single_photo", photoId: PHOTO, unitPriceMinor: "500", currency: "USD" }] },
    { id: "30000000-0000-4000-8000-000000000002", orderReference: "MP-AAAA", state: "awaiting_payment", currency: "USD", totalMinor: "2500", createdAt: "2026-12-07T09:00:00Z", paidAt: null, items: [{ id: ORDER, productKind: "all_event_photos", photoId: null, unitPriceMinor: "2500", currency: "USD" }] },
  ],
};

describe("purchase page view", () => {
  it("renders paid prices, orders and checkout with accessible structure", () => {
    const html = render(base);
    assert.match(html, /<h1>Your photo orders<\/h1>/);
    assert.match(html, /role="alert">Synthetic error/);
    assert.match(html, /USD 25\.00/);
    assert.match(html, /Single photos cost USD 5\.00 each/);
    assert.match(html, /name="newOrderId" value="50000000-0000-4000-8000-000000000001"/);
    assert.match(html, /aria-label="Continue to payment for order MP-0123456789ABCDEF"/);
    assert.equal((html.match(/Continue to payment</g) ?? []).length, 1);
    assert.match(html, /Waiting for payment/);
    assert.match(html, /aria-labelledby="orders-title"/);
    assert.match(html, /flex-wrap:wrap/);
    assert.doesNotMatch(html, /photoId|synthetic-participant-token/);
  });

  it("shows free, prepaid, not-ready and owned states without purchase buttons where none apply", () => {
    assert.match(render({ ...base, galleryMode: "free", orders: [] }), /Get all my photos/);
    const prepaid = render({ ...base, galleryMode: "prepaid", orders: [] });
    assert.match(prepaid, /Photos are prepaid/);
    assert.doesNotMatch(prepaid, /<button/);
    const notReady = render({ ...base, paymentsReady: false, orders: [] });
    assert.match(notReady, /Purchases are not open yet/);
    assert.doesNotMatch(notReady, /<button/);
    const owned = render({ ...base, ownsAllEventPhotos: true, orders: [] });
    assert.match(owned, /You own all your photos/);
    assert.doesNotMatch(owned, /<button/);
  });
});

describe("participant session token", () => {
  it("passes a well-formed session value through", () => {
    const value = "v1.local.abcDEF0123456789_-.sig";
    assert.equal(participantTokenFrom(value), value);
  });

  it("refuses a missing, short or header-breaking value", () => {
    for (const value of [undefined, null, "", "short", "abc;def=ghijklmnopqrstu", "abcdefghijklmnop\r\nX: y", "a b".repeat(10)]) {
      assert.equal(participantTokenFrom(value), null);
    }
  });

  it("accepts exactly what the sign-in code's isOpaque accepts", async () => {
    const { isOpaque } = await import("../src/lib/participant-auth.ts");
    const samples = [
      "v1.local.abcDEF0123456789_-.sig",
      "short",
      "a".repeat(15),
      "a".repeat(16),
      "a".repeat(2048),
      "a".repeat(2049),
      "abc;def=ghijklmnopqrstu",
      "abcdefghijklmnop\r\nX: y",
      "a b".repeat(10),
      "",
    ];
    for (const value of samples) {
      assert.equal(participantTokenFrom(value) !== null, isOpaque(value), value.slice(0, 20));
    }
  });
});
