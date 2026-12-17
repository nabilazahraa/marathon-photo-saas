import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import {
  COVERS,
  MAX_LISTED_COUPONS,
  STATUS_LABEL,
  codeLine,
  couponStatus,
  couponUse,
  expiryLine,
  preview,
  previewMissing,
  previewNote,
  readiness,
  standing,
  standingLines,
  type Coupon,
} from "../src/lib/coupons.ts";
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
    assert.match(readOrderFlash({ n: "coupon_paid" }).notice ?? "", /ready to download/);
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

// P6-031: the Coupons page from the approved round 27 boards (StaffEventCoupons-p0e8,
// StaffEventCouponsNew-7x7g, StaffEventCouponsStates-l2dm).
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]/coupons";
const page = read(`${DIR}/page.tsx`);
const form = read(`${DIR}/NewCoupon.tsx`);
const css = read(`${DIR}/coupons.css`);
const actions = read(`${DIR}/actions.ts`);
const lib = read("src/lib/coupons.ts");
const squash = (s: string) => s.replace(/\s+/g, " ");

const NOW = Date.parse("2026-12-17T12:00:00Z");
const coupon = (over: Partial<Coupon> = {}): Coupon => ({
  id: "60000000-0000-4000-8000-000000000001",
  name: "Finishers",
  percentOff: 20,
  appliesTo: "any",
  kind: "shared",
  code: "FINISH20",
  codeCount: 1,
  maxUses: null,
  expiresAt: null,
  active: true,
  used: 0,
  reserved: 0,
  ...over,
});

describe("coupon status", () => {
  it("is Off first, then Expired, then Used up when paid and held uses reach the limit", () => {
    assert.equal(couponStatus(coupon(), NOW), "on");
    assert.equal(couponStatus(coupon({ active: false, expiresAt: "2026-12-10T00:00:00Z" }), NOW), "off");
    assert.equal(couponStatus(coupon({ expiresAt: "2026-12-17T12:00:00Z" }), NOW), "expired");
    assert.equal(couponStatus(coupon({ expiresAt: "2026-12-20T00:00:00Z" }), NOW), "on");
    assert.equal(couponStatus(coupon({ maxUses: 200, used: 197, reserved: 3 }), NOW), "used_up");
    assert.equal(couponStatus(coupon({ maxUses: 200, used: 197, reserved: 2 }), NOW), "on");
    assert.equal(couponStatus(coupon({ kind: "single_use", code: null, codeCount: 2, used: 1, reserved: 1 }), NOW), "used_up");
    assert.equal(couponStatus(coupon({ used: 5000 }), NOW), "on", "no use limit");
    assert.deepEqual(STATUS_LABEL, { on: "On", off: "Off", used_up: "Used up", expired: "Expired" });
  });
});

describe("the Used cell", () => {
  it("draws used and held against the limit, and a line without a bar when there is none", () => {
    assert.deepEqual(couponUse(coupon({ maxUses: 200, used: 120, reserved: 3 })), {
      bar: { usedPct: 60, heldPct: 61.5, label: "120 used, 3 held, of 200" },
      n: "120",
      text: " of 200, 3 unpaid holding it",
    });
    assert.deepEqual(couponUse(coupon({ used: 88 })), { bar: null, n: "88", text: " paid orders, no use limit" });
    assert.equal(couponUse(coupon({ used: 1, reserved: 2 })).text, " paid order, no use limit, 2 unpaid holding it");
    assert.deepEqual(couponUse(coupon({ kind: "single_use", code: null, codeCount: 40 })), {
      bar: { usedPct: 0, heldPct: 0, label: "0 used, of 40" },
      n: "0",
      text: " of 40 codes",
    });
    assert.equal(couponUse(coupon({ maxUses: 10, used: 12 })).bar?.usedPct, 100, "never past the end");
  });

  it("says what the code and the expiry are", () => {
    assert.equal(codeLine(coupon()), "One code for everyone");
    assert.equal(codeLine(coupon({ kind: "single_use", codeCount: 25 })), "25 single-use codes");
    assert.equal(codeLine(coupon({ kind: "single_use", codeCount: 1 })), "1 single-use code");
    const fmt = (iso: string) => `[${iso}]`;
    assert.equal(expiryLine(coupon(), NOW, fmt), "No expiry");
    assert.equal(expiryLine(coupon({ expiresAt: "2026-12-20T18:59:00Z" }), NOW, fmt), "Expires [2026-12-20T18:59:00Z]");
    assert.equal(expiryLine(coupon({ expiresAt: "2026-12-10T18:59:00Z" }), NOW, fmt), "Expired [2026-12-10T18:59:00Z]");
    assert.equal(COVERS.any, "Single photos and the all-photos package");
  });
});

describe("the strip", () => {
  it("counts coupons on and off and paid orders that used one, from the loaded list", () => {
    const list = [coupon({ used: 120, reserved: 3 }), coupon({ used: 88 }), coupon({ active: false })];
    const s = standing(list);
    assert.deepEqual(s, { on: 2, off: 1, used: 208, held: 3, capped: false });
    assert.deepEqual(standingLines(s, list.length), {
      onThen: "1 off. One that’s expired or used up is refused even while on.",
      usedThen: "Refunded ones included. 3 unpaid orders hold one now.",
    });
    assert.deepEqual(standingLines(standing([]), 0), { onThen: "None made yet.", usedThen: "Refunded ones included." });
    assert.equal(standingLines(standing([coupon({ reserved: 1 })]), 1).usedThen, "Refunded ones included. 1 unpaid order holds one now.");
    const full = standing(Array.from({ length: MAX_LISTED_COUPONS }, () => coupon()));
    assert.match(standingLines(full, MAX_LISTED_COUPONS).usedThen, /Counted over the newest 200 coupons\.$/);
  });

  it("says whether coupons work now, by the API's own checks", () => {
    const live = { galleryMode: "paid", status: "published" };
    assert.deepEqual(readiness(live, { enabled: true }), {
      ok: true,
      lead: "Coupons work now:",
      text: "the gallery is Paid and selling is on.",
      link: { label: "Sales and refunds", page: "sales" },
    });
    assert.deepEqual(readiness(live, { enabled: false }), {
      ok: false,
      lead: "Coupons don’t work now:",
      text: "selling is off.",
      link: { label: "Sales and refunds", page: "sales" },
    });
    assert.equal(readiness({ ...live, galleryMode: "free" }, { enabled: true }).text, "the gallery is Free, so nothing is sold.");
    assert.equal(readiness({ ...live, galleryMode: "prepaid" }, null).text, "the gallery is Prepaid, so nothing is sold.");
    assert.equal(readiness({ ...live, galleryMode: "free" }, null).link.page, "gallery-mode");
    assert.equal(readiness({ ...live, status: "draft" }, { enabled: true }).text, "the event isn’t live, so runners can’t buy.");
    assert.deepEqual(readiness(live, null), {
      ok: false,
      lead: "Selling not checked:",
      text: "it could not be read just now. Coupons work only while selling is on.",
      link: { label: "Sales and refunds", page: "sales" },
    });
  });

  it("matches the API: coupons only in a Paid, published gallery", () => {
    const routes = readFileSync(join(WEB, "../api/src/marathon_api/coupons_routes.py"), "utf8");
    assert.match(routes, /if not published:\s+return refusal\(request, Refused\("gallery_closed"\)\)/);
    assert.match(routes, /if mode != "paid":\s+return refusal\(request, Refused\("gallery_mode_changed"\)\)/);
  });
});

describe("the money preview", () => {
  const prices = [
    { productKind: "single_photo", currency: "PKR", priceMinor: "50000" },
    { productKind: "all_event_photos", currency: "PKR", priceMinor: "250000" },
  ];

  it("shows what a runner pays for what the coupon covers, at the event's prices", () => {
    assert.deepEqual(preview(prices, 20, "any"), [
      { kind: "single_photo", what: "A single photo, PKR 500", pays: "PKR 400" },
      { kind: "all_event_photos", what: "The all-photos package, PKR 2,500", pays: "PKR 2,000" },
    ]);
    assert.deepEqual(preview(prices, 50, "single_photo"), [{ kind: "single_photo", what: "A single photo, PKR 500", pays: "PKR 250" }]);
    assert.deepEqual(preview(prices, 100, "all_event_photos"), [{ kind: "all_event_photos", what: "The all-photos package, PKR 2,500", pays: "PKR 0" }]);
    assert.deepEqual(preview([prices[0]!], 20, "all_event_photos"), []);
  });

  it("rounds the discount down, as the API does, so the runner pays the rest", () => {
    // coupons.py discount_for: eligible_minor * percent_off // 100.
    const api = readFileSync(join(WEB, "../api/src/marathon_api/coupons.py"), "utf8");
    assert.match(api, /def discount_for\(eligible_minor: int, percent_off: int\) -> int:[\s\S]{0,120}return eligible_minor \* percent_off \/\/ 100/);
    for (const minor of [1, 7, 99, 1005, 12345, 99999, 250001]) {
      for (const pct of [10, 20, 30, 70, 90, 100]) {
        const pays = minor - Math.floor((minor * pct) / 100);
        const [item] = preview([{ productKind: "single_photo", currency: "PKR", priceMinor: String(minor) }], pct, "single_photo");
        const whole = Math.floor(pays / 100).toLocaleString("en-GB");
        const cents = pays % 100;
        assert.equal(item!.pays, `PKR ${whole}${cents === 0 ? "" : `.${String(cents).padStart(2, "0")}`}`, `${minor} at ${pct}%`);
      }
    }
    assert.equal(preview([{ productKind: "single_photo", currency: "PKR", priceMinor: "1005" }], 20, "any")[0]!.pays, "PKR 8.04");
  });

  it("says how it rounds, and what is missing", () => {
    assert.equal(previewNote(20), "The discount rounds down, so a runner never pays less than 80% of the price.");
    assert.equal(previewNote(50), "The discount rounds down, so a runner never pays less than 50% of the price.");
    assert.equal(previewNote(100), "A 100% coupon takes no payment: runners get the photos straight away.");
    assert.equal(previewMissing(prices, "any"), null);
    assert.equal(previewMissing([prices[0]!], "any"), null);
    assert.equal(previewMissing([], "any"), "No prices are set yet. Set them on Prices and fees to see what runners pay.");
    assert.equal(previewMissing([prices[0]!], "all_event_photos"), "No price is set for the all-photos package yet.");
    assert.equal(previewMissing([prices[1]!], "single_photo"), "No price is set for single photos yet.");
    assert.equal(previewMissing(null, "any"), "This event’s prices could not be loaded just now.");
  });

  it("works out no fee or payout amount", () => {
    for (const source of [lib, form, page]) {
      assert.doesNotMatch(source, /You get|paidOut|\* ?20\b|0\.2\b|20n\b/);
    }
    assert.doesNotMatch(form, /Fotosho’s 20%<\/dt>/);
    assert.ok(form.includes("Fotosho’s 20% is of what the runner pays after the discount."));
  });
});

describe("the Coupons page", () => {
  it("keeps the billing gate, the reads and the actions", () => {
    assert.match(page, /await requireEvent\(orgId, eventId, "billing"\)/);
    assert.match(page, /load\(client\.get<\{ coupons: Coupon\[\] \}>\(`\$\{api\}\/coupons`\)\)/);
    assert.match(page, /optional\(client\.get<EventPayments>\(`\$\{api\}\/payments`\)\)/);
    assert.match(page, /optional\(client\.get<Page<Price>>\(`\$\{api\}\/pricing`\)\)/);
    assert.match(page, /<form action=\{setCouponActive\}>/);
    assert.match(page, /action=\{createCoupon\}/);
    assert.match(page, /href=\{`\$\{base\}\/\$\{coupon\.id\}\/codes\.csv`\} download/);
    for (const field of ['name="couponId"', 'name="active"', 'name="organizationId"', 'name="eventId"']) assert.ok(page.includes(field), field);
    for (const field of ['name="name"', 'name="percentOff"', 'name="appliesTo"', 'name="kind"', 'value="shared"', 'value="single_use"', 'name="code"', 'name="maxUses"', 'name="count"', 'name="expiresAt"']) {
      assert.ok(form.includes(field), field);
    }
    assert.ok(form.includes('pattern="[A-Za-z0-9 \\-]{6,40}"'));
  });

  it("brings New coupon refusals back to the form and marks the new coupon by id", () => {
    assert.match(actions, /orgId && eventId \? `\$\{path\}\?form=new#new` : path,/);
    assert.match(actions, /const id = parseUuid\(created\?\.id\);/);
    assert.match(actions, /return \{ notice: "coupon_created", path: id \? `\$\{path\}\?added=\$\{id\}` : path \};/);
    assert.match(actions, /"coupon_code_taken",/);
    assert.match(page, /const formError = pick\(query\.form\) === "new" \? flash\.error : null;/);
    assert.match(page, /const added = parseUuid\(pick\(query\.added\)\);/);
    assert.match(page, /className=\{coupon\.id === added \? "is-fresh" : undefined\}/);
  });

  it("uses the board's wording", () => {
    for (const text of [
      "Codes runners type when they buy, for a percentage off. Fotosho’s 20% is taken on what they pay after the discount.",
      "New coupon",
      "Coupons turned on",
      "Paid orders used a coupon",
      "Your coupons",
      "No coupons yet",
      "Make one with New coupon. Runners type the code when they buy.",
      "Download codes (CSV)",
      "How coupons work",
      "Runners see the code box only when the gallery is Paid and selling is on.",
      "Each runner can use a coupon once. Codes ignore capitals, spaces and hyphens.",
      "An unpaid order holds its coupon use; it’s let go after 30 minutes if checkout never starts.",
      "Runners can no longer use it; orders already placed keep their discount.",
      "Taken on what the runner pays after the discount. A 100% coupon takes no payment, so no fee.",
      "An order that used a coupon is refunded in full, never line by line.",
    ]) assert.ok(squash(page).includes(text), text);
    assert.ok(
      squash(page).includes(
        "Newest first, up to 200. Used counts paid orders, refunded ones included. On each bar, dark is used and light is held by an unpaid order: for 30 minutes if checkout never starts, otherwise until the payment finishes or fails. A coupon can’t be edited or deleted: turn it off and make a new one.",
      ),
    );
    for (const text of [
      "for you, not the code",
      "for everyone, like a poster or a newsletter",
      "6 or more letters and digits, or leave empty and we make one",
      "one per person, each works once",
      "up to 1,000",
      "Each code works once. Download them as a CSV after creating the coupon, to hand out.",
      "Each runner can use a coupon once.",
      "Create coupon",
      "At this event’s prices. Changes as you pick the discount and what it applies to.",
      "Runner pays",
    ]) assert.ok(squash(form).includes(text), text);
    assert.match(form, /optional, \{timezoneName\} time/);
    assert.match(form, /With \{percent\}% off/);
  });

  it("has one lime button, no New tags, no Sales with it column and no sample data", () => {
    assert.equal((page + form).match(/hm-btn--primary/g)?.length, 1);
    assert.match(form, /<button type="submit" className="hm-btn hm-btn--primary">Create coupon<\/button>/);
    assert.doesNotMatch(page + form, />New</);
    assert.doesNotMatch(page + form, /Sales with it/);
    for (const sample of ["Early bird", "EARLYBIRD", "CLUB10", "Volunteers", "LAUNCH30", "Marshals", "K7MRQ2XA", "Rivertown", "City Half", "Asia/Karachi", "PKR"]) {
      assert.ok(!page.includes(sample) && !form.includes(sample), sample);
    }
  });
});

describe("coupons.css", () => {
  it("keeps to the hm- system: prefixed selectors, tokens, no animation or tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const split = (list: string) => list.split(/,(?![^(]*\))/).map((x) => x.trim());
    const selectors = [...plain.matchAll(/([^{}]+)\{[^{}]*\}/g)].flatMap((m) => split(m[1]!)).filter((x) => x && !x.startsWith("@"));
    assert.ok(selectors.length > 40);
    for (const selector of selectors) assert.match(selector, /^(\.hm\b|\.hm-)/, selector);
    assert.doesNotMatch(plain, /transition(?!: none)|animation|@keyframes/);
    assert.doesNotMatch(plain, /letter-spacing: (?!0;)/);
    assert.doesNotMatch(plain, /#[0-9a-f]{3,6}\b/i, "colours come from tokens");
    assert.match(plain, /min-height: 44px/);
    assert.match(plain, /:focus-visible/);
  });
});
