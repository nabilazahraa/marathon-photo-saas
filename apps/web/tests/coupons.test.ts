import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buyOutcome } from "../src/lib/gallery-shop.ts";
import { couponDiscount, createOrdersClient, OrderApiError, parseCouponCode, readOrderFlash, type FetchLike, type Order } from "../src/lib/orders.ts";
import { eventNav } from "../src/lib/roles.ts";

// P5-013: organizer coupons in the runner's buy bar and the organizer's event pages.
const ORDER = "50000000-0000-4000-8000-000000000001";

function client(response: () => Response) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return response();
  };
  const orders = createOrdersClient({ baseUrl: "http://api.internal/", token: "v1.local.synthetic", origin: "https://web.example.invalid", fetchImpl });
  return { calls, orders };
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("coupon codes", () => {
  it("normalizes like the API and refuses unusable input", () => {
    assert.equal(parseCouponCode(" race-day 20 "), "RACEDAY20");
    assert.equal(parseCouponCode("ab"), null);
    assert.equal(parseCouponCode("bad!code"), null);
    assert.equal(parseCouponCode(null), null);
    assert.equal(parseCouponCode("x".repeat(33)), null);
  });

  it("works out the discount, rounding down, only for what the coupon covers", () => {
    const quote = { name: "Finishers", percentOff: 20, appliesTo: "single_photo" as const };
    assert.equal(couponDiscount(quote, "single_photo", "1005"), "201");
    assert.equal(couponDiscount(quote, "all_event_photos", "2500"), null);
    assert.equal(couponDiscount({ ...quote, appliesTo: "any", percentOff: 100 }, "all_event_photos", "2500"), "2500");
    assert.equal(couponDiscount(null, "single_photo", "500"), null);
    assert.equal(couponDiscount(quote, "single_photo", null), null);
  });
});

describe("orders client", () => {
  it("sends the normalized coupon with the order, and none when the field is empty", async () => {
    const { calls, orders } = client(() => json({ galleryMode: "paid", order: null, accessGranted: false, ownedPhotoOverlap: [], supersededOrderIds: [] }, 201));
    await orders.create(ORDER, [{ productKind: "all_event_photos" }], "save-20");
    await orders.create(ORDER, [{ productKind: "all_event_photos" }], "");
    assert.deepEqual(JSON.parse(String(calls[0]!.init.body)).couponCode, "SAVE20");
    assert.equal("couponCode" in JSON.parse(String(calls[1]!.init.body)), false);
    // A typed value that cannot be a code is refused before anything is sent.
    await assert.rejects(orders.create(ORDER, [{ productKind: "all_event_photos" }], "AB-C"), (error: unknown) => error instanceof OrderApiError && error.reason === "coupon_invalid");
    assert.equal(calls.length, 2);
  });

  it("checks a coupon with the site origin and keeps only fixed reasons", async () => {
    const { calls, orders } = client(() => json({ name: "Finishers", percentOff: 50, appliesTo: "any" }));
    assert.deepEqual(await orders.checkCoupon("half off"), { name: "Finishers", percentOff: 50, appliesTo: "any" });
    assert.equal(calls[0]!.url, "http://api.internal/v1/participant/coupons/check");
    assert.equal((calls[0]!.init.headers as Record<string, string>).Origin, "https://web.example.invalid");
    const refused = client(() => json({ reason: "coupon_used_up", detail: "ignored" }, 409)).orders;
    await assert.rejects(refused.checkCoupon("CODE1"), (error: unknown) => error instanceof OrderApiError && error.reason === "coupon_used_up");
    // Nothing usable typed: no request, the same refusal as an unknown code.
    const none = client(() => json({}));
    await assert.rejects(none.orders.checkCoupon("!"), (error: unknown) => error instanceof OrderApiError && error.reason === "coupon_invalid");
    assert.equal(none.calls.length, 0);
  });

  it("explains coupon refusals with fixed messages", () => {
    assert.match(readOrderFlash({ e: "coupon_already_used" }).error ?? "", /already used this coupon/);
    assert.match(readOrderFlash({ e: "coupon_hold_expired" }).error ?? "", /30 minutes/);
    assert.match(readOrderFlash({ n: "coupon_paid" }).notice ?? "", /unlocked/);
  });
});

describe("buy outcome", () => {
  it("shows the coupon notice when a coupon paid the whole order", () => {
    const order = { id: ORDER, state: "paid" } as Order;
    assert.deepEqual(
      buyOutcome({ galleryMode: "paid", order, accessGranted: true, ownedPhotoOverlap: [], supersededOrderIds: [] }, { orderId: ORDER, state: "paid" }),
      { go: "notice", notice: "coupon_paid" },
    );
  });
});

describe("event navigation", () => {
  it("offers Coupons to billing roles only", () => {
    assert.ok(eventNav("owner", "/e").some((item) => item.label === "Coupons"));
    assert.ok(eventNav("billing", "/e").some((item) => item.label === "Coupons"));
    assert.ok(!eventNav("photographer", "/e").some((item) => item.label === "Coupons"));
  });
});
