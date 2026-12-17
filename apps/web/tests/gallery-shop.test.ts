import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import {
  buyOutcome,
  forgetSelection,
  galleryShop,
  keepEnterFromBuying,
  MAX_SELECTION,
  orderLabel,
  overlapsOpenPayment,
  packageBeatsSelection,
  packageWorthOffering,
  purchaseFrom,
  restoreSelection,
  sameEvent,
  selectionTotal,
  startingSelection,
  tileState,
  toggleSelection,
  type GalleryShop,
} from "../src/lib/gallery-shop.ts";
import type { CheckoutResult, EntitlementList, Order, OrderCreated, OrderList } from "../src/lib/orders.ts";

const EVENT = "10000000-0000-4000-8000-000000000001";
const PHOTO = (n: number) => `40000000-0000-4000-8000-0000000000${String(n).padStart(2, "0")}`;
const ORDER = (n: number) => `30000000-0000-4000-8000-00000000000${n}`;
const single = { productKind: "single_photo" as const, currency: "PKR", priceMinor: "50000" };
const pack = { productKind: "all_event_photos" as const, currency: "PKR", priceMinor: "500000" };

function order(n: number, state: Order["state"], photos: number[], everything = false): Order {
  const items = photos.map((photo, i) => ({ id: `7000000${i}-0000-4000-8000-00000000000${n}`, productKind: "single_photo" as const, photoId: PHOTO(photo), unitPriceMinor: "50000", currency: "PKR" }));
  if (everything) items.push({ id: `79999999-0000-4000-8000-00000000000${n}`, productKind: "all_event_photos" as never, photoId: null as never, unitPriceMinor: "500000", currency: "PKR" });
  const total = (50000 * photos.length + (everything ? 500000 : 0)).toString();
  return { id: ORDER(n), orderReference: `MP-000${n}`, state, currency: "PKR", totalMinor: total, createdAt: "2026-12-11T10:00:00Z", paidAt: null, items };
}

const list = (extra: Partial<OrderList> = {}): OrderList => ({
  galleryMode: "paid",
  paymentsReady: true,
  ownsAllEventPhotos: false,
  prices: [pack, single],
  orders: [],
  ...extra,
});

const owns = (galleryOpen: boolean, ...kinds: Array<"event_all" | number>): EntitlementList => ({
  galleryOpen,
  entitlements: kinds.map((kind, i) => ({
    id: `60000000-0000-4000-8000-00000000000${i}`,
    accessKind: kind === "event_all" ? "event_all" : "photo",
    photoId: kind === "event_all" ? null : PHOTO(kind),
    grantReason: "purchase",
    validUntil: null,
  })),
});

const created = (orderId: string | null, accessGranted = false): OrderCreated => ({
  galleryMode: orderId ? "paid" : "free",
  order: orderId ? order(1, "pending", [1]) : null,
  accessGranted,
  ownedPhotoOverlap: [],
  supersededOrderIds: [],
});
const checkout = (state: CheckoutResult["state"], paymentUrl?: string | null): CheckoutResult => ({ orderId: ORDER(1), state, paymentUrl });

describe("gallery buying: what a form may ask for and where a buy ends (P5-011)", () => {
  it("turns ticked photo ids into single-photo lines, once each", () => {
    assert.deepEqual(purchaseFrom(null, [PHOTO(1), PHOTO(2), PHOTO(1).toUpperCase()]), {
      ok: true,
      orderIdField: "newOrderId",
      items: [{ productKind: "single_photo", photoId: PHOTO(1) }, { productKind: "single_photo", photoId: PHOTO(2) }],
    });
  });

  it("refuses nothing ticked, malformed ids, files and more than one order holds", () => {
    assert.deepEqual(purchaseFrom(null, []), { ok: false, failure: "nothing_selected" });
    for (const bad of ["x", "", `${PHOTO(1)} `, `${PHOTO(1)}?a=1`, "../orders", 7, null, {}, new Blob(["x"])]) {
      assert.deepEqual(purchaseFrom(null, [PHOTO(2), bad]), { ok: false, failure: "invalid" });
    }
    const many = Array.from({ length: MAX_SELECTION + 1 }, (_, i) => `40000000-0000-4000-8000-${String(i).padStart(12, "0")}`);
    assert.deepEqual(purchaseFrom(null, many), { ok: false, failure: "invalid" });
    assert.equal(purchaseFrom(null, many.slice(1)).ok, true);
    // 101 values that are the same 100 photos are one order.
    assert.equal(purchaseFrom(null, [...many.slice(1), many[1]]).ok, true);
  });

  it("buys the package only for the exact word, ignoring any ticks sent with it", () => {
    const pkg = { ok: true, orderIdField: "packageOrderId", items: [{ productKind: "all_event_photos" }] };
    assert.deepEqual(purchaseFrom("package", []), pkg);
    assert.deepEqual(purchaseFrom("package", [PHOTO(1), "junk"]), pkg);
    for (const other of ["Package", "all", "", null, undefined, ["package"]]) {
      const result = purchaseFrom(other, [PHOTO(1)]);
      assert.equal(result.ok && result.orderIdField, "newOrderId");
    }
  });

  it("goes to payment only for an order that is waiting for payment", () => {
    assert.deepEqual(buyOutcome(created(ORDER(1)), checkout("awaiting_payment")), { go: "payment", url: `/participant/orders/${ORDER(1)}/pay` });
    assert.deepEqual(buyOutcome(created(ORDER(1)), checkout("awaiting_payment", "https://pay.example.invalid/x")), { go: "payment", url: "https://pay.example.invalid/x" });
    // Anything but an https page from the API falls back to the site's own payment page.
    for (const url of ["http://pay.example.invalid/x", "javascript:alert(1)", "//evil.example.invalid", "/events/x"]) {
      assert.deepEqual(buyOutcome(created(ORDER(1)), checkout("awaiting_payment", url)), { go: "payment", url: `/participant/orders/${ORDER(1)}/pay` });
    }
  });

  it("reports a repeated settled order instead of offering payment again", () => {
    assert.deepEqual(buyOutcome(created(ORDER(1)), checkout("paid")), { go: "notice", notice: "paid" });
    for (const state of ["cancelled", "failed", "refunded", "partially_refunded", "pending"] as const) {
      assert.deepEqual(buyOutcome(created(ORDER(1)), checkout(state, "https://pay.example.invalid/x")), { go: "failure" });
    }
    assert.deepEqual(buyOutcome(created(ORDER(1)), null), { go: "failure" });
  });

  it("claims free access only when the API granted it", () => {
    assert.deepEqual(buyOutcome(created(null, true), null), { go: "notice", notice: "granted" });
    assert.deepEqual(buyOutcome(created(null, false), null), { go: "failure" });
  });
});

describe("gallery buying: no two payments for the same photo (P5-011)", () => {
  const one = (photo: number) => [{ productKind: "single_photo" as const, photoId: PHOTO(photo) }];
  const everything = [{ productKind: "all_event_photos" as const }];

  it("refuses the package beside any open payment, and photos beside an open package payment", () => {
    const singlesOpen = [order(1, "awaiting_payment", [1, 2])];
    assert.equal(overlapsOpenPayment(singlesOpen, everything), true);
    assert.equal(overlapsOpenPayment(singlesOpen, one(1)), true);
    assert.equal(overlapsOpenPayment(singlesOpen, [{ productKind: "single_photo", photoId: PHOTO(2).toUpperCase() }]), true);
    // Other photos can still be bought beside open single-photo payments.
    assert.equal(overlapsOpenPayment(singlesOpen, one(3)), false);
    const packageOpen = [order(1, "awaiting_payment", [], true)];
    assert.equal(overlapsOpenPayment(packageOpen, one(3)), true);
    assert.equal(overlapsOpenPayment(packageOpen, everything), true);
  });

  it("ignores orders that are not waiting for payment, and the order being continued", () => {
    for (const state of ["pending", "paid", "failed", "cancelled", "refunded", "partially_refunded"] as const) {
      assert.equal(overlapsOpenPayment([order(1, state, [1], true)], everything), false);
      assert.equal(overlapsOpenPayment([order(1, state, [1], true)], one(1)), false);
    }
    assert.equal(overlapsOpenPayment([], everything), false);
    const mine = [order(1, "awaiting_payment", [], true)];
    assert.equal(overlapsOpenPayment(mine, mine[0]!.items, ORDER(1)), false);
    assert.equal(overlapsOpenPayment(mine, mine[0]!.items, ORDER(2)), true);
    // A double click: the second submit finds its own order already waiting for payment.
    const doubleClick = [order(1, "awaiting_payment", [1, 2])];
    assert.equal(overlapsOpenPayment(doubleClick, [...one(1), ...one(2)], ORDER(1)), false);
    assert.equal(overlapsOpenPayment(doubleClick, [...one(1), ...one(2)]), true);
  });

  it("marks a not-started order that overlaps a payment in progress as blocked", () => {
    // A not-started package beside single photos being paid for, and the reverse.
    const a = galleryShop(list({ orders: [order(1, "awaiting_payment", [1]), order(2, "pending", [], true)] }), owns(true), 30);
    assert.deepEqual(a.unfinished.map((entry) => [entry.id, entry.blocked]), [[ORDER(1), false], [ORDER(2), true]]);
    const b = galleryShop(list({ orders: [order(1, "awaiting_payment", [], true), order(2, "pending", [3])] }), owns(true), 30);
    assert.deepEqual(b.unfinished.map((entry) => [entry.id, entry.blocked]), [[ORDER(1), false], [ORDER(2), true]]);
    // Different photos do not block each other.
    const free = galleryShop(list({ orders: [order(1, "awaiting_payment", [1]), order(2, "pending", [3])] }), owns(true), 30);
    assert.deepEqual(free.unfinished.map((entry) => entry.blocked), [false, false]);
  });

  it("treats a form's event as the same only when it is the session's event exactly", () => {
    assert.equal(sameEvent(EVENT, EVENT), true);
    assert.equal(sameEvent(EVENT.toUpperCase(), EVENT), true);
    for (const value of [null, undefined, "", ORDER(1), `${EVENT} `, `/events/${EVENT}/me`, `https://example.invalid/${EVENT}`, [EVENT], 7, new Blob([EVENT])]) {
      assert.equal(sameEvent(value, EVENT), false);
    }
    // Nobody signed in: nothing is the same event.
    assert.equal(sameEvent(EVENT, null), false);
  });

  it("stops Enter in a tick box and nothing else", () => {
    const pressed = (key: string) => {
      let stopped = 0;
      keepEnterFromBuying({ key, preventDefault: () => { stopped += 1; } });
      return stopped;
    };
    assert.equal(pressed("Enter"), 1);
    for (const key of [" ", "Tab", "a", "Escape", "enter"]) assert.equal(pressed(key), 0);
  });

  it("forgets a tab's ticks and ignores storage that is missing or refuses", () => {
    const removed: string[] = [];
    forgetSelection({ removeItem: (key) => { removed.push(key); } }, "k1");
    assert.deepEqual(removed, ["k1"]);
    forgetSelection(null, "k2");
    forgetSelection(undefined, "k2");
    forgetSelection({ removeItem: () => { throw new Error("denied"); } }, "k3");
  });
});

describe("gallery ticks (P5-011)", () => {
  it("starts a page with stored ticks and early ticks, minus photos here that cannot be bought", () => {
    const onPage = new Set([PHOTO(1), PHOTO(2), PHOTO(3)]);
    const buyable = new Set([PHOTO(2), PHOTO(3)]);
    // PHOTO(9) is on another page: kept. PHOTO(1) is here but owned: dropped.
    assert.deepEqual(startingSelection([PHOTO(9), PHOTO(1), PHOTO(3)], [PHOTO(2), PHOTO(3)], onPage, buyable), [PHOTO(9), PHOTO(3), PHOTO(2)]);
    assert.deepEqual(startingSelection([], [], onPage, buyable), []);
  });

  it("ticks and unticks without duplicates and never past one order", () => {
    assert.deepEqual(toggleSelection([PHOTO(1)], PHOTO(2), true), [PHOTO(1), PHOTO(2)]);
    assert.deepEqual(toggleSelection([PHOTO(1), PHOTO(2)], PHOTO(1), true), [PHOTO(2), PHOTO(1)]);
    assert.deepEqual(toggleSelection([PHOTO(1), PHOTO(2)], PHOTO(1), false), [PHOTO(2)]);
    assert.deepEqual(toggleSelection([], PHOTO(1), false), []);
    const full = Array.from({ length: MAX_SELECTION }, (_, i) => `40000000-0000-4000-8000-${String(i).padStart(12, "0")}`);
    assert.deepEqual(toggleSelection(full, "49999999-0000-4000-8000-000000000001", true), full);
    assert.equal(toggleSelection(full, full[0]!, false).length, MAX_SELECTION - 1);
  });
});

describe("gallery shop: what is offered (P5-011)", () => {
  it("offers the package only when it costs less than the remaining photos bought singly", () => {
    // 5 photos at 500 = 2,500 against a 5,000 package: not offered (the owner's own test).
    assert.equal(galleryShop(list(), owns(true), 5).package, null);
    // 10 photos cost exactly the package: still not cheaper.
    assert.equal(galleryShop(list(), owns(true), 10).package, null);
    assert.deepEqual(galleryShop(list(), owns(true), 11).package, pack);
    // Photos already owned singly do not count towards the comparison.
    assert.equal(galleryShop(list(), owns(true, 1, 2), 12).package, null);
    assert.deepEqual(galleryShop(list(), owns(true, 1), 12).package, pack);
    assert.equal(packageWorthOffering(pack, single, 0), false);
    assert.equal(packageWorthOffering(null, single, 50), false);
  });

  it("offers the package when there is no single price or the currencies differ", () => {
    const onlyPackage = galleryShop(list({ prices: [pack] }), owns(true), 3);
    assert.equal(onlyPackage.kind, "paid");
    assert.equal(onlyPackage.single, null);
    assert.deepEqual(onlyPackage.package, pack);
    assert.equal(packageWorthOffering(pack, { ...single, currency: "USD" }, 1), true);
    // No photos yet: nothing to buy.
    assert.equal(galleryShop(list({ prices: [pack] }), owns(true), 0).kind, "none");
  });

  it("shows no shop for unreadable offers, payments off, no prices or malformed prices", () => {
    assert.equal(galleryShop(null, null, 5).kind, "none");
    assert.equal(galleryShop(list({ paymentsReady: false }), owns(true), 50).kind, "none");
    assert.equal(galleryShop(list({ prices: [] }), owns(true), 50).kind, "none");
    const bad = galleryShop(list({ prices: [{ ...single, priceMinor: "5e4" }, { ...pack, priceMinor: "-1" }] }), owns(true), 50);
    assert.equal(bad.kind, "none");
  });

  it("reports free and prepaid galleries without anything to tick", () => {
    const free = galleryShop(list({ galleryMode: "free" }), owns(true), 5);
    assert.equal(free.kind, "free");
    assert.equal(tileState(free, PHOTO(1)), "plain");
    const prepaid = galleryShop(list({ galleryMode: "prepaid" }), owns(true), 5);
    assert.equal(prepaid.kind, "prepaid");
    assert.equal(tileState(prepaid, PHOTO(1)), "plain");
  });

  it("gives each photo one state: owned, being paid for, buyable or preview only", () => {
    const shop = galleryShop(
      list({ orders: [order(1, "awaiting_payment", [2]), order(2, "pending", [3]), order(3, "paid", [1]), order(4, "cancelled", [4])] }),
      owns(true, 1),
      5,
    );
    assert.equal(tileState(shop, PHOTO(1)), "owned");
    assert.equal(tileState(shop, PHOTO(2)), "paying");
    // An order whose payment never started does not lock its photos: a new order replaces it.
    assert.equal(tileState(shop, PHOTO(3)), "buyable");
    assert.equal(tileState(shop, PHOTO(4)), "buyable");
    assert.deepEqual(shop.unfinished.map((entry) => [entry.id, entry.state, entry.label, entry.totalMinor]), [
      [ORDER(1), "awaiting_payment", "1 photo", "50000"],
      [ORDER(2), "pending", "1 photo", "50000"],
    ]);
  });

  it("never shows Download while the gallery is closed or the entitlements are unknown", () => {
    const closed = galleryShop(list(), owns(false, 1), 5);
    assert.equal(closed.downloadsOpen, false);
    // Owned, so not sold again, but no Download either.
    assert.equal(tileState(closed, PHOTO(1)), "plain");
    const unknown = galleryShop(list(), null, 5);
    assert.equal(tileState(unknown, PHOTO(1)), "buyable");
    assert.equal(unknown.downloadsOpen, false);
  });

  it("turns every photo into a download once the runner owns all their photos", () => {
    for (const shop of [
      galleryShop(list({ ownsAllEventPhotos: true }), owns(true, "event_all"), 5),
      galleryShop(list(), owns(true, "event_all"), 5),
      galleryShop(list({ galleryMode: "free", ownsAllEventPhotos: true }), owns(true, "event_all"), 5),
    ]) {
      assert.equal(shop.kind, "none");
      assert.equal(shop.ownsAll, true);
      assert.equal(tileState(shop, PHOTO(4)), "owned");
    }
    // The orders list said so but the entitlements could not be read: no Download, nothing sold.
    const unread = galleryShop(list({ ownsAllEventPhotos: true }), null, 5);
    assert.equal(unread.kind, "none");
    assert.equal(tileState(unread, PHOTO(4)), "plain");
  });

  it("sells nothing else while a payment for all the runner's photos is open", () => {
    // The API would accept single photos beside an open package payment: paying both
    // would charge twice for the same photos, so the website offers neither.
    const shop = galleryShop(list({ orders: [order(1, "awaiting_payment", [], true)] }), owns(true, 1), 40);
    assert.equal(shop.kind, "paid");
    assert.equal(shop.package, null);
    assert.equal(shop.allPaying, true);
    assert.equal(shop.canTick, false);
    assert.equal(tileState(shop, PHOTO(2)), "paying");
    assert.equal(tileState(shop, PHOTO(1)), "owned");
    assert.equal(shop.unfinished[0]?.label, "All your photos");
  });

  it("does not offer the package while single photos are being paid for", () => {
    const shop = galleryShop(list({ orders: [order(1, "awaiting_payment", [2])] }), owns(true), 40);
    assert.equal(shop.package, null);
    assert.equal(shop.canTick, true);
    assert.equal(tileState(shop, PHOTO(2)), "paying");
    assert.equal(tileState(shop, PHOTO(3)), "buyable");
    // An order whose payment never started blocks nothing: the package is still offered.
    assert.deepEqual(galleryShop(list({ orders: [order(1, "pending", [2])] }), owns(true), 40).package, pack);
  });

  it("shows unfinished orders only where they can still be paid", () => {
    const orders = [order(1, "awaiting_payment", [2]), order(2, "pending", [3])];
    for (const extra of [{ galleryMode: "free" as const }, { galleryMode: "prepaid" as const }, { paymentsReady: false }]) {
      const shop = galleryShop(list({ ...extra, orders }), owns(true), 5);
      assert.deepEqual(shop.unfinished, []);
      assert.equal(tileState(shop, PHOTO(2)), "plain");
    }
    // Every remaining photo is being paid for: the banner still shows, nothing else does.
    const allInOrder = galleryShop(list({ prices: [single], orders: [order(1, "awaiting_payment", [1, 2])] }), owns(true), 2);
    assert.equal(allInOrder.kind, "paid");
    assert.equal(allInOrder.unfinished.length, 1);
  });

  it("adds up a selection exactly and says when the package is the better buy", () => {
    assert.equal(selectionTotal(single, 3), "150000");
    assert.equal(selectionTotal(single, 0), "0");
    assert.equal(selectionTotal({ ...single, priceMinor: "999999999999999999" }, 100), "99999999999999999900");
    assert.equal(selectionTotal(null, 3), null);
    assert.equal(selectionTotal(single, -1), null);
    assert.equal(selectionTotal(single, 1.5), null);
    const shop = { single, package: pack } as Pick<GalleryShop, "single" | "package">;
    assert.equal(packageBeatsSelection(shop, 9), false);
    // The same price is not "costs less".
    assert.equal(packageBeatsSelection(shop, 10), false);
    assert.equal(packageBeatsSelection(shop, 11), true);
    assert.equal(packageBeatsSelection(shop, 0), false);
    assert.equal(packageBeatsSelection({ single, package: null }, 50), false);
    assert.equal(orderLabel(order(1, "pending", [1, 2], true)), "All your photos and 2 photos");
  });

  it("restores only well-formed photo ids from browser storage", () => {
    assert.deepEqual(restoreSelection(JSON.stringify([PHOTO(1), PHOTO(1).toUpperCase(), "x", 7, null, PHOTO(2)])), [PHOTO(1), PHOTO(2)]);
    for (const stored of [null, undefined, "", "not json", "{}", '"text"', "[[]]"]) assert.deepEqual(restoreSelection(stored), []);
    const many = Array.from({ length: 150 }, (_, i) => `40000000-0000-4000-8000-${String(i).padStart(12, "0")}`);
    assert.equal(restoreSelection(JSON.stringify(many)).length, MAX_SELECTION);
  });
});

const cwd = fileURLToPath(new URL("..", import.meta.url));
const CLASSES = { grid: "grid", item: "item", tile: "tile", pick: "pick", pickNote: "pickNote", bar: "bar", barRow: "barRow", barButtons: "barButtons", barNote: "barNote", offer: "offer", banner: "banner", bannerForm: "bannerForm" };
const THUMB = (n: number) => `https://synthetic-previews.s3.amazonaws.com/thumbnails/${n}.jpg?X-Amz-Signature=t`;
const PREVIEW = (n: number) => `https://synthetic-previews.s3.amazonaws.com/previews/${n}.jpg?X-Amz-Signature=p`;
const photos = [1, 2, 3, 4, 5].map((n) => ({ photoId: PHOTO(n), previewUrl: PREVIEW(n), thumbnailUrl: THUMB(n) }));

function renderShop(shop: GalleryShop, extra: Record<string, unknown> = {}): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { GalleryShopView } from "./src/app/events/[eventId]/me/GalleryShopView.tsx";
    const props = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(GalleryShopView, { ...props, buyNow: "/buy", startCheckout: "/checkout", getFreeAccess: "/free", downloadPhoto: "/download" })));
  `, JSON.stringify({ photos, shop, eventId: EVENT, storageKey: `marathon-photo:selection:${EVENT}:8999`, newOrderId: "50000000-0000-4000-8000-000000000001", packageOrderId: "50000000-0000-4000-8000-000000000002", classes: CLASSES, ...extra })], { cwd, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("gallery shop view (P5-011)", () => {
  it("renders a tick box per buyable photo tied to one buy form that goes straight to payment", () => {
    const html = renderShop(galleryShop(list(), owns(true), 5));
    assert.equal((html.match(/type="checkbox"/g) ?? []).length, 5);
    assert.equal((html.match(/name="photoId"/g) ?? []).length, 5);
    assert.equal((html.match(/form="gallery-buy"/g) ?? []).length, 5);
    assert.match(html, /aria-label="Select photo 1 of 5 to buy"/);
    assert.match(html, /<form id="gallery-buy" class="bar" aria-label="Buy photos" action="\/buy">/);
    assert.match(html, /name="from" value="gallery"/);
    assert.match(html, new RegExp(`name="event" value="${EVENT}"`));
    assert.match(html, /name="newOrderId" value="50000000-0000-4000-8000-000000000001"/);
    assert.match(html, /name="packageOrderId" value="50000000-0000-4000-8000-000000000002"/);
    assert.match(html, /Tick the photos you want\. PKR 500\.00 each\./);
    assert.match(html, /<button type="submit">Buy now<\/button>/);
    // 5 photos at 500 against a 5,000 package: the worse price is not pushed.
    assert.doesNotMatch(html, /Buy all my photos|5000\.00/);
    // Watermarked previews only, opened safely.
    assert.equal((html.match(/rel="noopener noreferrer"/g) ?? []).length, 5);
    assert.equal((html.match(/referrerPolicy="no-referrer"/g) ?? []).length, 5);
    assert.doesNotMatch(html, />Download<\/button>/);
  });

  it("offers the package with its own order id when it is the cheaper way", () => {
    const html = renderShop(galleryShop(list(), owns(true), 30));
    assert.match(html, /PKR 500\.00 each · or all your photos for PKR 5000\.00/);
    assert.match(html, /<button type="submit" value="package" class="secondary" name="buy">Buy all my photos<\/button>/);
    assert.match(html, /Or all your photos for PKR 5000\.00/);
    assert.match(html, /All your photos also covers photos of you added later/);
  });

  it("shows Download on owned photos, a note on photos being paid for and tick boxes on the rest", () => {
    const shop = galleryShop(list({ orders: [order(1, "awaiting_payment", [2]), order(2, "pending", [3])] }), owns(true, 1), 5);
    const html = renderShop(shop);
    assert.equal((html.match(/<button type="submit" aria-label="Download photo \d of 5">Download<\/button>/g) ?? []).length, 1);
    assert.match(html, new RegExp(`<form class="pick" action="/download"><input type="hidden" name="from" value="gallery"/><input type="hidden" name="photoId" value="${PHOTO(1)}"/>`));
    assert.equal((html.match(/Payment started/g) ?? []).length, 1);
    assert.equal((html.match(/type="checkbox"/g) ?? []).length, 3);
    assert.match(html, new RegExp(`href="/participant/orders/${ORDER(1)}/pay" aria-label="Finish paying for order MP-0001"`));
    assert.match(html, /You started paying for 1 photo \(PKR 500\.00\)/);
    assert.match(html, new RegExp(`<form class="bannerForm" action="/checkout"><input type="hidden" name="from" value="gallery"/><input type="hidden" name="orderId" value="${ORDER(2)}"/>`));
    assert.match(html, /aria-label="Continue to payment for order MP-0002"/);
  });

  it("shows only downloads once everything is owned, and no buy form", () => {
    const html = renderShop(galleryShop(list({ ownsAllEventPhotos: true }), owns(true, "event_all"), 5));
    assert.equal((html.match(/>Download<\/button>/g) ?? []).length, 5);
    assert.match(html, /You own all your photos from this event/);
    assert.doesNotMatch(html, /type="checkbox"|gallery-buy|Buy now/);
  });

  it("offers free access with one button and sells nothing in free or prepaid galleries", () => {
    const free = renderShop(galleryShop(list({ galleryMode: "free" }), owns(true), 5));
    assert.match(free, new RegExp(`<form class="banner" action="/free"><input type="hidden" name="from" value="gallery"/><input type="hidden" name="event" value="${EVENT}"/><input type="hidden" name="newOrderId" value="50000000-0000-4000-8000-000000000002"/>`));
    assert.match(free, /Get my photos/);
    assert.doesNotMatch(free, /type="checkbox"|Buy now|PKR/);
    const prepaid = renderShop(galleryShop(list({ galleryMode: "prepaid" }), owns(true), 5));
    assert.match(prepaid, /Photos for this event are prepaid/);
    assert.doesNotMatch(prepaid, /<button|type="checkbox"/);
  });

  it("does not ask the runner to tick when nothing on a one-page gallery can be ticked", () => {
    const allOwnedSingly = galleryShop(list({ prices: [single] }), owns(true, 1, 2, 3, 4, 5), 5);
    const html = renderShop(allOwnedSingly);
    assert.equal((html.match(/>Download<\/button>/g) ?? []).length, 5);
    assert.doesNotMatch(html, /Tick the photos|Buy now|gallery-buy|each/);
    // With more pages, photos elsewhere may still be ticked.
    assert.match(renderShop(allOwnedSingly, { morePages: true }), /Tick the photos you want/);
  });

  it("locks every photo while a payment for all the runner's photos is open", () => {
    const html = renderShop(galleryShop(list({ orders: [order(1, "awaiting_payment", [], true)] }), owns(true), 30));
    assert.equal((html.match(/Payment started/g) ?? []).length, 5);
    assert.doesNotMatch(html, /type="checkbox"|gallery-buy|Buy now|Buy all my photos/);
    assert.match(html, /You started paying for all your photos \(PKR 5000\.00\)/);
    assert.match(html, /To change the order, finish or cancel the payment first/);
  });

  it("forgets this tab's ticks on sign out", () => {
    const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
      import { createElement } from "react";
      import { renderToStaticMarkup } from "react-dom/server";
      import { GallerySignOut } from "./src/app/events/[eventId]/me/GalleryShopView.tsx";
      process.stdout.write(renderToStaticMarkup(createElement(GallerySignOut, { action: "/out", storageKey: "k" })));
    `], { cwd, encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr);
    // P6-018: the board's small outlined button in the runner's row (no spacing of its own).
    assert.match(result.stdout, /<form action="\/out"><button type="submit" class="hm-btn hm-btn--secondary hm-btn--small">Sign out<\/button><\/form>/);
  });

  it("wires the tested helpers into the view: sign out, the buy form and the tick boxes", () => {
    // The helpers are executed by their own tests; here only that the view uses them. That
    // Enter does not buy and that sign out empties the store was also checked in a browser.
    const view = readFileSync(new URL("../src/app/events/[eventId]/me/GalleryShopView.tsx", import.meta.url), "utf8").replace(/\r\n/g, "\n");
    assert.equal((view.match(/onSubmit=\{\(\) => forgetSelection\(storageOf\(\), storageKey\)\}/g) ?? []).length, 2);
    assert.match(view, /type="checkbox"[\s\S]{0,700}onKeyDown=\{keepEnterFromBuying\}\s*\/>/);
  });

  it("offers no Continue to payment for an order that overlaps a payment in progress", () => {
    const html = renderShop(galleryShop(list({ orders: [order(1, "awaiting_payment", [1]), order(2, "pending", [], true)] }), owns(true), 30));
    assert.match(html, /Your unpaid order for all your photos \(PKR 5000\.00\) waits\s+until the payment you already started is finished or cancelled/);
    assert.doesNotMatch(html, /Continue to payment|action="\/checkout"/);
    assert.match(html, /Finish paying/);
  });

  it("stays a plain gallery of previews when the offer cannot be read", () => {
    const html = renderShop(galleryShop(null, null, 5));
    assert.equal((html.match(/<img /g) ?? []).length, 5);
    assert.doesNotMatch(html, /<button|type="checkbox"|<form/);
  });
});

function renderPayment(order: Order | null, extra: Record<string, unknown> = {}): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    import { PaymentView } from "./src/app/participant/orders/[orderId]/pay/PaymentView.tsx";
    const props = JSON.parse(process.argv[1]);
    process.stdout.write(renderToStaticMarkup(createElement(PaymentView, { ...props, pay: "/pay" })));
  `, JSON.stringify({ order, thumbnails: { [PHOTO(1)]: THUMB(1) }, galleryHref: `/events/${EVENT}`, ...extra })], { cwd, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

describe("payment page view (P5-011)", () => {
  it("shows the chosen photos, the total, Pay, Cancel and the way back", () => {
    const html = renderPayment(order(1, "awaiting_payment", [1, 2]));
    assert.match(html, /You are buying 2 photos/);
    assert.match(html, /Total <strong class="hm-co-rcpt__total">PKR 1000\.00<\/strong>/);
    assert.match(html, /Order MP-0001/);
    assert.equal((html.match(/<img /g) ?? []).length, 1);
    assert.match(html, /alt="Photo 1 of 2 in this order"/);
    // A photo whose thumbnail could not be read is listed by number.
    assert.match(html, /<span class="hm-co-thumb hm-co-thumb--none">Photo 2<\/span>/);
    assert.match(html, new RegExp(`<a class="hm-link hm-co-back" href="/events/${EVENT}">Back to your photos</a>`));
    assert.match(html, /<button type="submit" class="hm-btn hm-btn--primary">Pay PKR 1000\.00<\/button>/);
    assert.match(html, /name="outcome" value="cancelled"\/><button type="submit" class="hm-btn hm-btn--secondary">Cancel this order<\/button>/);
    assert.match(html, /Test payment: no money moves/);
  });

  it("describes the package without listing photos", () => {
    const html = renderPayment(order(1, "awaiting_payment", [], true));
    assert.match(html, /You are buying all your photos/);
    assert.match(html, /including any added later/);
    assert.doesNotMatch(html, /<img |<ul/);
  });

  it("offers no payment for a missing, paid or not-started order", () => {
    for (const html of [renderPayment(null), renderPayment(order(1, "paid", [1])), renderPayment(order(1, "pending", [1]))]) {
      assert.doesNotMatch(html, /<form|<button|<img /);
      assert.match(html, /Back to your photos/);
    }
    assert.match(renderPayment(null, { galleryHref: null }), /href="\/participant\/orders">Your orders</);
  });
});

describe("gallery buying actions (P5-011)", () => {
  // Line endings differ between checkouts (core.autocrlf); the source is compared as LF.
  const actions = readFileSync(new URL("../src/app/participant/orders/actions.ts", import.meta.url), "utf8").replace(/\r\n/g, "\n");

  it("takes the return page's event from the server session, never from the form", () => {
    assert.match(actions, /eventId = await signedInEventId\(\)/);
    assert.match(actions, /return eventId \? `\/events\/\$\{eventId\}` : PAGE;/);
    // The only form value that steers a redirect is the fixed word "gallery".
    assert.match(actions, /formData\.get\("from"\) !== "gallery"\) return PAGE;/);
    assert.doesNotMatch(actions, /redirect\(\s*String\(|formData\.get\("(next|return|redirect|url|eventId)"\)/);
    // Every redirect is a fixed page plus a fixed code, the payment address the outcome
    // function vetted, or the https download link.
    const redirects = [...actions.matchAll(/redirect\(([^)]*)\)/g)].map((match) => match[1]);
    assert.deepEqual(redirects.sort(), ["`${page}?e=${failure}`", "`${page}?n=${notice}`", "next", "outcome.url", "url"]);
  });

  it("reads only ids, fixed words and the event to compare from a form, and never a price", () => {
    const fields = [...actions.matchAll(/formData\.get(?:All)?\("([A-Za-z]+)"\)/g)].map((match) => match[1]);
    // P5-013: couponCode is a code the API checks and prices, never a price.
    assert.deepEqual([...new Set(fields)].sort(), ["buy", "couponCode", "event", "from", "orderId", "outcome", "photoId"]);
    assert.match(actions, /parseOrderId\(formData\.get\(field\)\)/);
    assert.match(actions, /purchaseFrom\(formData\.get\("buy"\), formData\.getAll\("photoId"\)\)/);
    assert.match(actions, /outcome = buyOutcome\(created, created\.order \? await orders\.checkout\(created\.order\.id\) : null\);/);
  });

  it("orders nothing from a gallery page of another event than the session's", () => {
    // The form's event is compared with the session's and used for nothing else.
    assert.match(actions, /if \(!sameEvent\(formData\.get\("event"\), eventId\)\) failed\("wrong_event", `\/events\/\$\{eventId\}`\);/);
    assert.equal((actions.match(/formData\.get\("event"\)/g) ?? []).length, 1);
    assert.match(actions, /export async function buyNow\(formData: FormData\): Promise<void> \{\n  await requireSameEvent\(formData\);/);
    assert.match(actions, /export async function buyPackage\(formData: FormData\): Promise<void> \{\n  if \(formData\.get\("from"\) === "gallery"\) await requireSameEvent\(formData\);/);
  });

  it("looks at the runner's orders at the moment of buying, not only when the page was rendered", () => {
    // A stale page (browser Back, a second tab) must not open a payment that overlaps one in progress.
    // This submit's own order id is left out, so a double click replays the order.
    assert.match(actions, /const orderId = orderIdFrom\(formData, purchase\.orderIdField\);/);
    assert.match(actions, /if \(overlapsOpenPayment\(\(await orders\.list\(\)\)\.orders, purchase\.items, orderId\)\) throw new OrderApiError\(409, "in_open_order"\);\n[^\n]*\n    const created = await orders\.create\(orderId, purchase\.items, formData\.get\("couponCode"\)\);/);
    assert.match(actions, /if \(order\?\.state === "pending" && overlapsOpenPayment\(mine, order\.items, order\.id\)\) throw new OrderApiError\(409, "in_open_order"\);\n    const result = await orders\.checkout\(orderId\);/);
  });
});
