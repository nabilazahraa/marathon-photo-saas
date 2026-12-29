import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  OrderApiError,
  createOrdersClient,
  describeOrderError,
  downloadablePhotos,
  failureFor,
  newOrderId,
  participantTokenFrom,
  safePaymentUrl,
  readOrderFlash,
  type EntitlementList,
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
    assert.equal(describeOrderError(error), "You already own this. You can download it now.");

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
    // P4-010: inherited property names from the URL are not notices.
    for (const n of ["constructor", "toString", "__proto__", "hasOwnProperty"]) assert.equal(readOrderFlash({ n }).notice, null);
    assert.match(readOrderFlash({ n: "created_replaced" }).notice ?? "", /replaces an earlier unpaid order/);
    assert.deepEqual(readOrderFlash({ n: "<b>hi</b>", e: "anything" }), { notice: null, error: null });
    assert.equal(readOrderFlash({ n: "paid" }).notice, "Payment received. Your photos are ready to download.");
    assert.equal(readOrderFlash({ e: "nothing_selected" }).error, "Tick at least one photo first.");
    assert.match(readOrderFlash({ e: "wrong_event" }).error ?? "", /signed in to a different event .* nothing was ordered/);
  });
});

function render(list: OrderList, extra: Record<string, unknown> = {}): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { OrdersView } from "./src/app/participant/orders/OrdersView.tsx";
    const list = JSON.parse(process.argv[1]);
    const extra = JSON.parse(process.argv[2]);
    process.stdout.write(renderToStaticMarkup(createElement(OrdersView, { list, newOrderId: "50000000-0000-4000-8000-000000000001", buyPackage: "/buy", startCheckout: "/checkout", error: "Synthetic error", ...extra })));
  `, JSON.stringify(list), JSON.stringify(extra)], { cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8" });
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
    // The payment in progress is for another photo, so the not-started order can continue.
    const other = { ...base.orders[1]!, items: [{ id: ORDER, productKind: "single_photo" as const, photoId: "20000000-0000-4000-8000-000000000009", unitPriceMinor: "2500", currency: "USD" }] };
    const html = render({ ...base, orders: [base.orders[0]!, other] });
    assert.match(html, /<h1 class="hm-co__h">Your photo orders<\/h1>/);
    assert.match(html, /role="alert">Synthetic error/);
    assert.match(html, /USD 25\.00/);
    assert.match(html, /Single photos cost USD 5\.00 each\. Tick the ones you want in your gallery/);
    // P5-011: photos are bought in the gallery, so the paid offer has no buy form here.
    assert.doesNotMatch(html, /Buy all my photos|name="newOrderId"/);
    assert.doesNotMatch(html, /Back to your photos|Choose photos in your gallery/);
    assert.match(html, /aria-label="Continue to payment for order MP-0123456789ABCDEF"/);
    assert.equal((html.match(/Continue to payment</g) ?? []).length, 1);
    assert.match(html, /Waiting for payment/);
    assert.match(html, /aria-labelledby="orders-title"/);
    // P6-037: the order rows wrap through checkout.css; no inline styles are left.
    assert.doesNotMatch(html, /style=/);
    assert.doesNotMatch(html, /photoId|synthetic-participant-token/);
  });

  it("offers no Continue to payment for an order that overlaps a payment in progress (P5-011)", () => {
    // base: a not-started single photo beside a package payment in progress.
    const html = render(base);
    assert.doesNotMatch(html, /Continue to payment|action="\/checkout"/);
    assert.match(html, /This order waits until the payment you already started is finished or cancelled/);
    assert.match(html, /Go to payment/);
  });

  it("links back to the runner's gallery, where photos are bought (P5-011)", () => {
    const href = "/events/10000000-0000-4000-8000-000000000001";
    const html = render(base, { galleryHref: href });
    assert.match(html, new RegExp(`<a class="hm-link hm-co-back" href="${href}">Back to your photos</a>`));
    assert.match(html, new RegExp(`<a class="hm-btn hm-btn--secondary" href="${href}">Choose photos in your gallery</a>`));
    const packageOnly = render({ ...base, prices: [base.prices[0]!], orders: [] }, { galleryHref: href });
    assert.match(packageOnly, /All your photos cost USD 25\.00\. Buy them in your gallery/);
    const nothing = render({ ...base, prices: [], orders: [] }, { galleryHref: href });
    assert.match(nothing, /Nothing is on sale right now/);
    assert.doesNotMatch(nothing, /Choose photos in your gallery/);
  });

  it("shows free, prepaid, not-ready and owned states without purchase buttons where none apply", () => {
    const free = render({ ...base, galleryMode: "free", orders: [] });
    assert.match(free, /Get all my photos/);
    assert.match(free, /name="newOrderId" value="50000000-0000-4000-8000-000000000001"/);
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

const THUMB = (n: number) => `https://synthetic-previews.s3.amazonaws.com/thumbnails/${n}.jpg?X-Amz-Signature=t`;
const GPHOTO = (n: number) => `40000000-0000-4000-8000-00000000000${n}`;
const gallery = [1, 2, 3].map((n) => ({ photoId: GPHOTO(n), thumbnailUrl: THUMB(n) }));
const entitled = (galleryOpen: boolean, ...kinds: Array<"event_all" | string>): EntitlementList => ({
  galleryOpen,
  entitlements: kinds.map((kind, i) => ({
    id: `60000000-0000-4000-8000-00000000000${i}`,
    accessKind: kind === "event_all" ? "event_all" : "photo",
    photoId: kind === "event_all" ? null : kind,
    grantReason: "purchase",
    validUntil: null,
  })),
});

describe("downloadable photos (P5-008)", () => {
  it("offers every gallery photo for all my photos, with thumbnails, once each", () => {
    const result = downloadablePhotos(entitled(true, "event_all", GPHOTO(2)), [...gallery, gallery[0]!]);
    assert.deepEqual(result, gallery);
  });

  it("keeps single purchases listed alongside all my photos, even without the gallery", () => {
    const outside = "40000000-0000-4000-8000-000000000009";
    assert.deepEqual(downloadablePhotos(entitled(true, "event_all", outside), gallery), [
      ...gallery,
      { photoId: outside, thumbnailUrl: null },
    ]);
    assert.deepEqual(downloadablePhotos(entitled(true, "event_all", outside), []), [{ photoId: outside, thumbnailUrl: null }]);
  });

  it("lists package photos the gallery hides for now, only for the package (P6-054)", () => {
    const hidden = "40000000-0000-4000-8000-000000000008";
    const all = { ...entitled(true, "event_all"), packagePhotoIds: [hidden, GPHOTO(1)] };
    assert.deepEqual(downloadablePhotos(all, gallery), [...gallery, { photoId: hidden, thumbnailUrl: null }]);
    assert.deepEqual(downloadablePhotos(all, []).map((photo) => photo.photoId), [hidden, GPHOTO(1)]);
    const one = { ...entitled(true, GPHOTO(2)), packagePhotoIds: [hidden] };
    assert.deepEqual(downloadablePhotos(one, gallery).map((photo) => photo.photoId), [GPHOTO(2)]);
    assert.deepEqual(downloadablePhotos({ ...all, galleryOpen: false }, gallery), []);
  });

  it("offers only single purchases otherwise, with a thumbnail when the gallery has one", () => {
    const outside = "40000000-0000-4000-8000-000000000009";
    assert.deepEqual(downloadablePhotos(entitled(true, GPHOTO(2), outside, GPHOTO(2)), gallery), [
      { photoId: GPHOTO(2), thumbnailUrl: THUMB(2) },
      { photoId: outside, thumbnailUrl: null },
    ]);
  });

  it("offers nothing when the gallery is closed, nothing is owned or entitlements are unknown", () => {
    assert.deepEqual(downloadablePhotos(entitled(false, "event_all"), gallery), []);
    assert.deepEqual(downloadablePhotos(entitled(true), gallery), []);
    assert.deepEqual(downloadablePhotos(null, gallery), []);
  });
});

describe("downloads section (P5-008)", () => {
  const owned = { ...base, ownsAllEventPhotos: true, orders: [] };

  it("shows a thumbnail and a Download button for each owned photo", () => {
    const html = render(owned, { entitlements: entitled(true, "event_all"), downloads: gallery, downloadPhoto: "/download" });
    assert.equal((html.match(/>Download<\/button>/g) ?? []).length, 3);
    assert.equal((html.match(/<form action="\/download">/g) ?? []).length, 3);
    for (const n of [1, 2, 3]) assert.match(html, new RegExp(`name="photoId" value="${GPHOTO(n)}"`));
    assert.match(html, /reload the page if one\s+stops showing/);
    assert.doesNotMatch(html, /couldn&#x27;t load|couldn't load/);
    assert.match(html, /aria-label="Download photo 2 of 3"/);
    assert.match(html, /alt="Your photo 1 of 3"/);
    assert.match(html, /referrerPolicy="no-referrer"|referrerpolicy="no-referrer"/i);
    assert.match(html, /link works for two minutes/);
    assert.doesNotMatch(html, /Download them from your gallery/);
  });

  it("explains an empty or closed download list without buttons", () => {
    const empty = render(owned, { entitlements: entitled(true, "event_all"), downloads: [], downloadPhoto: "/download" });
    assert.match(empty, /appear here as soon as they are in your gallery/);
    assert.doesNotMatch(empty, /<button/);
    const failed = render(owned, {
      entitlements: entitled(true, "event_all"),
      downloads: [],
      downloadsIncomplete: true,
      downloadPhoto: "/download",
    });
    assert.match(failed, /role="alert">We couldn(&#x27;|')t load all your photos just now\. Reload the page/);
    assert.doesNotMatch(failed, /appear here as soon as/);
    const partial = render(owned, {
      entitlements: entitled(true, "event_all"),
      downloads: gallery.slice(0, 1),
      downloadsIncomplete: true,
      downloadPhoto: "/download",
    });
    assert.equal((partial.match(/>Download<\/button>/g) ?? []).length, 1);
    assert.match(partial, /Reload the page to try again/);
    const closed = render(owned, { entitlements: entitled(false, "event_all"), downloads: gallery, downloadPhoto: "/download" });
    assert.match(closed, /gallery is closed/);
    assert.doesNotMatch(closed, /<button/);
  });

  it("labels a single purchase without a thumbnail by number", () => {
    const html = render(base, {
      entitlements: entitled(true, GPHOTO(1)),
      downloads: [{ photoId: GPHOTO(1), thumbnailUrl: null }],
      downloadPhoto: "/download",
    });
    assert.match(html, /<span class="hm-co-thumb hm-co-thumb--none">Photo 1<\/span>/);
    assert.equal((html.match(/>Download<\/button>/g) ?? []).length, 1);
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
