import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { backLink, noticeTone, stateTone, TRIP_FINISH, TRIP_STEPS, tripStatuses } from "../src/lib/checkout.ts";
import { readOrderFlash, type OrderList } from "../src/lib/orders.ts";

// P6-037 (round 33): the runner checkout pages. Display only; the payment, return and order
// logic keep their own tests (orders, gallery-shop, payment-simulation).

const cwd = fileURLToPath(new URL("..", import.meta.url));
const source = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const ORDER = "30000000-0000-4000-8000-000000000001";
const PHOTO = "40000000-0000-4000-8000-000000000001";

function render(module: string, name: string, props: unknown): string {
  const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
    import { createElement } from "react";
    import { renderToStaticMarkup } from "react-dom/server";
    const mod = await import(${JSON.stringify(module)});
    const props = JSON.parse(process.argv[1]);
    if (props.__actions) for (const key of props.__actions) props[key] = "/" + key;
    process.stdout.write(renderToStaticMarkup(createElement(mod[${JSON.stringify(name)}], props)));
  `, JSON.stringify(props)], { cwd, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

const list: OrderList = {
  galleryMode: "paid",
  paymentsReady: true,
  ownsAllEventPhotos: false,
  prices: [{ productKind: "single_photo", currency: "PKR", priceMinor: "50000" }],
  orders: [
    { id: ORDER, orderReference: "MP-0001", state: "paid", currency: "PKR", totalMinor: "100000", createdAt: "2026-12-07T10:00:00Z", paidAt: "2026-12-07T10:05:00Z", items: [] },
    { id: "30000000-0000-4000-8000-000000000002", orderReference: "MP-0002", state: "cancelled", currency: "PKR", totalMinor: "50000", createdAt: "2026-12-07T09:00:00Z", paidAt: null, items: [] },
  ],
};
const orders = (extra: Record<string, unknown> = {}) =>
  render("./src/app/participant/orders/OrdersView.tsx", "OrdersView", { list, newOrderId: "50000000-0000-4000-8000-000000000001", __actions: ["buyPackage", "startCheckout", "downloadPhoto"], ...extra });

describe("checkout display helpers (P6-037)", () => {
  it("walks the trip rail from checking the order to coming back", () => {
    assert.deepEqual(TRIP_STEPS.map((step) => step.title), ["Check your order", "Pay", "Come back"]);
    assert.equal(TRIP_FINISH.title, "Your photos are ready");
    assert.deepEqual(tripStatuses(1), ["now", "todo", "todo"]);
    assert.deepEqual(tripStatuses(3), ["done", "done", "now"]);
  });

  it("draws only fixed notice codes with the flag or the error style", () => {
    assert.equal(noticeTone({ n: "paid" }), "finish");
    assert.equal(noticeTone({ n: "coupon_paid" }), "finish");
    assert.equal(noticeTone({ n: "payment_not_completed" }), "error");
    for (const n of ["created", "checkout", "granted", "constructor", "<b>", undefined]) assert.equal(noticeTone({ n }), "plain");
    assert.equal(noticeTone({ n: ["paid", "paid"] }), "plain");
  });

  it("goes back to the gallery, or to the orders when the session names no event", () => {
    assert.deepEqual(backLink("/events/e"), { href: "/events/e", label: "Back to your photos" });
    assert.deepEqual(backLink(null), { href: "/participant/orders", label: "Your orders" });
    assert.equal(stateTone("paid"), "ok");
    for (const state of ["pending", "awaiting_payment", "failed", "cancelled", "refunded", "partially_refunded"] as const) assert.equal(stateTone(state), "plain");
  });

  it("says ready where the notices said unlock", () => {
    assert.equal(readOrderFlash({ n: "checkout" }).notice, "Checkout started. Your photos are ready once payment is confirmed.");
    assert.equal(readOrderFlash({ n: "coupon_paid" }).notice, "Coupon applied. Your photos are ready to download.");
    assert.equal(readOrderFlash({ n: "payment_not_completed" }).notice, "The payment did not complete, so nothing was bought.");
    for (const path of [
      "../src/lib/orders.ts",
      "../src/app/participant/orders/OrdersView.tsx",
      "../src/app/participant/orders/[orderId]/pay/LeavingView.tsx",
      "../src/app/participant/orders/[orderId]/pay/PaymentView.tsx",
      "../src/app/participant/orders/[orderId]/return/page.tsx",
    ]) {
      assert.doesNotMatch(source(path), /\bunlock/i, path);
    }
    // Review round 1: the gallery's waiting line says the same.
    const gallery = source("../src/app/events/[eventId]/me/GalleryShopView.tsx");
    assert.match(gallery, /Your photos are ready once payment is confirmed\./);
    assert.doesNotMatch(gallery, /photos unlock/);
  });
});

describe("trip rail (P6-037)", () => {
  const rail = (props: unknown) => render("./src/app/participant/orders/TripRail.tsx", "TripRail", props);

  it("marks the current step and ends on the flag, which is never current", () => {
    const html = rail({ current: 3, heading: "Where you are" });
    assert.match(html, /<aside class="hm-co-side" aria-labelledby="trip-title"><h2 id="trip-title">Where you are<\/h2>/);
    assert.equal((html.match(/hm-co-trip__s--done/g) ?? []).length, 2);
    assert.match(html, /<li class="hm-co-trip__s hm-co-trip__s--now" aria-current="step"><span class="hm-co-trip__m" aria-hidden="true">3<\/span><span class="hm-co-trip__t"><strong>Come back<\/strong>/);
    assert.equal((html.match(/aria-current/g) ?? []).length, 1);
    assert.match(html, /<li class="hm-co-trip__s hm-co-trip__s--fin"><span class="hm-co-flag" aria-hidden="true"><\/span><span class="hm-co-trip__t"><strong>Your photos are ready<\/strong> Once the payment is confirmed\.<\/span><\/li>/);
  });

  it("marks the current step in ink on a screen with a lime button", () => {
    const html = rail({ current: 1, quiet: true, heading: "What happens next" });
    assert.match(html, /<aside class="hm-co-side hm-co-side--quiet"/);
    assert.match(html, /hm-co-trip__s--now" aria-current="step"><span class="hm-co-trip__m" aria-hidden="true">1</);
    const css = source("../src/app/participant/orders/checkout.css");
    assert.match(css, /\.hm-co-side--quiet \.hm-co-trip__s--now \.hm-co-trip__m \{[^}]*background: var\(--color-paper\)/);
    assert.match(css, /\.hm-co-side--quiet \.hm-co-trip__s--now \.hm-co-trip__t strong \{ text-decoration-color: var\(--color-ink\); \}/);
  });

  it("puts the quiet rail on the payment page and the lime rail on the return page", () => {
    const pay = source("../src/app/participant/orders/[orderId]/pay/page.tsx");
    assert.match(pay, /<TripRail current=\{1\} quiet heading="What happens next" \/>/);
    const back = source("../src/app/participant/orders/[orderId]/return/page.tsx");
    assert.match(back, /<TripRail current=\{3\} heading="Where you are" \/>/);
    // The return page has no lime button, so its rail may carry the lime.
    assert.doesNotMatch(back, /hm-btn--primary/);
    // It still sends a settled order on to the runner's photos; it never says they are ready.
    assert.match(back, /redirect\(step\.notice \? `\$\{page\}\?n=\$\{step\.notice\}` : page\);/);
    assert.doesNotMatch(back, /photos are ready</);
  });
});

describe("payment hand-off (P6-037)", () => {
  it("shows the total large, one lime button and no previews or order number", () => {
    const html = render("./src/app/participant/orders/[orderId]/pay/LeavingView.tsx", "LeavingView", {
      orderId: ORDER, action: "https://pay.example.invalid/post", fields: [["TOKEN", "t"]], label: "2 photos", total: "PKR 1000.00", galleryHref: null,
    });
    assert.match(html, /You are paying <strong class="hm-co-rcpt__total">PKR 1000\.00<\/strong> for 2 photos\./);
    assert.match(html, /your photos are ready once the payment is confirmed/);
    assert.equal((html.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(html, /<a class="hm-link hm-co-back" href="\/participant\/orders">Your orders<\/a>/);
    // Tagged New on the board, owner decision pending: not built.
    assert.doesNotMatch(html, /<img|Order MP-|hm-co-rcpt__photos|New/);
  });
});

describe("your photo orders (P6-037)", () => {
  it("puts the paid notice on the flag and lists orders with their state chips", () => {
    const html = orders({ notice: "Payment received. Your photos are ready to download.", noticeTone: "finish", galleryHref: "/events/e" });
    assert.match(html, /<p class="hm-co-flash hm-co-flash--fin" role="status"><span class="hm-co-flag" aria-hidden="true"><\/span>Payment received\./);
    assert.match(html, /<div class="hm-co-ord__head"><h1 class="hm-co__h">Your photo orders<\/h1><a class="hm-link hm-co-back" href="\/events\/e">Back to your photos<\/a><\/div>/);
    assert.match(html, /<span class="hm-co-olist__st hm-co-olist__st--ok">Paid<\/span>/);
    assert.match(html, /<span class="hm-co-olist__st">Cancelled<\/span>/);
    assert.match(html, /<strong class="hm-co-olist__amt">PKR 1000\.00<\/strong>/);
    assert.doesNotMatch(html, /hm-btn--primary/);
  });

  it("shows a failed payment as an error and other notices plainly", () => {
    assert.match(orders({ notice: "x", noticeTone: "error" }), /<p class="hm-co-flash hm-co-flash--error" role="alert">x<\/p>/);
    assert.match(orders({ notice: "y" }), /<p class="hm-co-flash" role="status">y<\/p>/);
  });

  it("puts downloads first with buying more as the quiet box beside them", () => {
    const html = orders({
      entitlements: { galleryOpen: true, entitlements: [{ id: "e1", accessKind: "photo", photoId: PHOTO, grantReason: "purchase", validUntil: null }] },
      downloads: [{ photoId: PHOTO, thumbnailUrl: null }],
      galleryHref: "/events/e",
    });
    const downloads = html.indexOf("Your downloads");
    const offer = html.indexOf("Buy your photos");
    const list = html.indexOf('id="orders-title"');
    assert.ok(downloads > 0 && offer > downloads && list > offer);
    assert.match(html, /<p>Full quality, no watermark, until the gallery closes\.<\/p>/);
    assert.match(html, /<div class="hm-co-owns-row"><div class="hm-co-owns-main">/);
    assert.match(html, /<aside class="hm-co-more" aria-labelledby="offer-title"><h3 id="offer-title">Buy your photos<\/h3>/);
    assert.match(html, /<input type="hidden" name="photoId" value="40000000-0000-4000-8000-000000000001"\/><button type="submit" class="hm-btn hm-btn--secondary hm-btn--small" aria-label="Download photo 1 of 1">Download<\/button>/);
    assert.match(html, /A download link works for two minutes; click Download again for a new one\./);
    // No lime on this screen: Download and Choose photos are ink.
    assert.doesNotMatch(html, /hm-btn--primary/);
  });

  it("drops the expiry note when the gallery has closed", () => {
    const html = orders({ entitlements: { galleryOpen: false, entitlements: [{ id: "e1", accessKind: "event_all", photoId: null, grantReason: "purchase", validUntil: null }] }, downloads: [] });
    assert.match(html, /This gallery is closed, so downloads are no longer available\./);
    assert.doesNotMatch(html, /Full quality|two minutes|<form action="\/downloadPhoto"/);
  });

  it("keeps the free gallery's one lime button and its order id field", () => {
    const html = orders({ list: { ...list, galleryMode: "free", orders: [] } });
    assert.match(html, /<input type="hidden" name="newOrderId" value="50000000-0000-4000-8000-000000000001"\/><button type="submit" class="hm-btn hm-btn--primary">Get all my photos<\/button>/);
    assert.equal((html.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.match(html, /You have no orders yet\./);
  });

  it("keeps heading levels in order in every state (review round 1)", () => {
    const owned = { galleryOpen: true, entitlements: [{ id: "e1", accessKind: "photo", photoId: PHOTO, grantReason: "purchase", validUntil: null }] };
    const states = [
      orders(),
      orders({ list: { ...list, galleryMode: "free", orders: [] } }),
      orders({ list: { ...list, galleryMode: "prepaid" } }),
      orders({ list: { ...list, paymentsReady: false } }),
      orders({ list: { ...list, ownsAllEventPhotos: true } }),
      orders({ entitlements: owned, downloads: [{ photoId: PHOTO, thumbnailUrl: null }] }),
      orders({ entitlements: { ...owned, galleryOpen: false }, downloads: [] }),
    ];
    for (const html of states) {
      const levels = [...html.matchAll(/<h([1-6])\b/g)].map((match) => Number(match[1]));
      assert.equal(levels[0], 1, html);
      for (let i = 1; i < levels.length; i += 1) assert.ok(levels[i]! <= levels[i - 1]! + 1, `h${levels[i - 1]} then h${levels[i]}: ${html}`);
    }
    // The offer is an h2 on its own and an h3 inside "Your downloads".
    assert.match(states[0]!, /<aside class="hm-co-more" aria-labelledby="offer-title"><h2 id="offer-title">Buy your photos<\/h2>/);
    assert.match(states[5]!, /<aside class="hm-co-more" aria-labelledby="offer-title"><h3 id="offer-title">Buy your photos<\/h3>/);
  });

  it("gives the inline Go to payment link a 44px tap target on phones (review round 1)", () => {
    const html = orders({ list: { ...list, orders: [{ ...list.orders[0]!, state: "awaiting_payment" }] } });
    assert.match(html, new RegExp(`<a class="hm-link hm-co-tap" href="/participant/orders/${ORDER}/pay">Go to payment</a>`));
    const css = source("../src/app/participant/orders/checkout.css");
    const phones = css.slice(css.indexOf("@media (max-width: 60rem)"));
    assert.match(phones, /\.hm \.hm-co-tap \{ display: inline-flex; align-items: center; min-height: 44px; \}/);
    assert.match(phones, /\.hm-co-page \.hm-btn--small \{ min-height: 44px; \}/);
  });

  it("shows the signed-out prompt with one lime button", () => {
    const page = source("../src/app/participant/orders/page.tsx");
    assert.match(page, /<Link className="hm-btn hm-btn--primary" href="\/">Find your event<\/Link>/);
    assert.match(page, /noticeTone=\{noticeTone\(query\)\}/);
    assert.match(page, /error\.status !== 401\) throw error;/);
  });
});

describe("checkout.css (P6-037)", () => {
  const css = source("../src/app/participant/orders/checkout.css");

  it("uses only .hm selectors, tokens and no animation", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const selectors = [...plain.matchAll(/([^{}]+)\{/g)]
      .map((match) => match[1]!.trim())
      .filter((selector) => !selector.startsWith("@"))
      .flatMap((selector) => selector.split(",").map((part) => part.trim()));
    assert.ok(selectors.length > 40);
    for (const selector of selectors) assert.match(selector, /^\.hm\b|^\.hm-/, selector);
    assert.doesNotMatch(plain, /animation|transition|@keyframes|letter-spacing: 0\.[0-9]|font-variant: small-caps/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,6}\b|rgb\(|oklch\(/i);
    // Review round 1: sizes come from tokens; the 32px step marker is the one kept size.
    assert.doesNotMatch(plain, /clamp\(/);
    assert.deepEqual([...plain.matchAll(/(\d+)px/g)].map((match) => match[1]).sort(), ["32", "32", "32", "44", "44", "44", "64"]);
  });

  it("is loaded by the three checkout pages only", () => {
    for (const path of ["page.tsx", "[orderId]/pay/page.tsx", "[orderId]/return/page.tsx"]) {
      assert.match(source(`../src/app/participant/orders/${path}`), /import "(\.\/|\.\.\/\.\.\/)checkout\.css";/);
    }
  });
});
