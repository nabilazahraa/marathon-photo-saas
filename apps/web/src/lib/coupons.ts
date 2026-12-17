/**
 * P6-031: pure helpers for the organizer's Coupons page (round 27 boards). They only shape
 * what the API returned for this actor; the API stays the authority for every rule. Safe for
 * client components (no server imports).
 */
import { formatMoneyShort } from "./organizer-dashboard.ts";
import { couponDiscount, type ProductKind } from "./orders.ts";

export type CouponAppliesTo = "any" | "single_photo" | "all_event_photos";

/** One coupon as GET /v1/organizer/events/{id}/coupons returns it (P5-013). */
export interface Coupon {
  id: string;
  name: string;
  percentOff: number;
  appliesTo: CouponAppliesTo;
  kind: "shared" | "single_use";
  code: string | null;
  codeCount: number;
  maxUses: number | null;
  expiresAt: string | null;
  active: boolean;
  /** Paid orders, refunded ones included. */
  used: number;
  /** Unpaid orders still holding a use. */
  reserved: number;
}

/** The API lists the newest 200 (coupons_routes.py MAX_LISTED_COUPONS). */
export const MAX_LISTED_COUPONS = 200;
export const PERCENTS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100] as const;

/** What a coupon covers, as a row in the list says it. */
export const COVERS: Record<CouponAppliesTo, string> = {
  any: "Single photos and the all-photos package",
  single_photo: "Single photos",
  all_event_photos: "All-photos package",
};

/** The Applies to choices in the form (values are the API's). */
export const APPLIES_CHOICES: ReadonlyArray<{ value: CouponAppliesTo; label: string }> = [
  { value: "any", label: "Single photos and all-photos package" },
  { value: "single_photo", label: "Single photos" },
  { value: "all_event_photos", label: "All-photos package" },
];

export type CouponStatus = "on" | "off" | "used_up" | "expired";
export const STATUS_LABEL: Record<CouponStatus, string> = { on: "On", off: "Off", used_up: "Used up", expired: "Expired" };

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
const count = (n: number) => Math.max(0, n).toLocaleString("en-GB");

/** How many uses a coupon has: the use limit of a shared code, or the number of single-use codes. */
export function couponLimit(coupon: Coupon): number | null {
  return coupon.kind === "single_use" ? coupon.codeCount : coupon.maxUses;
}

export function isExpired(coupon: Coupon, now: number): boolean {
  if (!coupon.expiresAt) return false;
  const at = Date.parse(coupon.expiresAt);
  return Number.isFinite(at) && at <= now;
}

/**
 * The tag beside Turn off or on. Off wins (runners get "not valid"); then expired; then used up,
 * when paid and held uses reach the limit, as the API counts them (coupons.py unusable).
 */
export function couponStatus(coupon: Coupon, now: number): CouponStatus {
  if (!coupon.active) return "off";
  if (isExpired(coupon, now)) return "expired";
  const limit = couponLimit(coupon);
  if (limit !== null && coupon.used + coupon.reserved >= limit) return "used_up";
  return "on";
}

export interface CouponUse {
  /** Null when there is no limit (a shared code without a use limit): no bar. */
  bar: { usedPct: number; heldPct: number; label: string } | null;
  /** The figure set in ink, then the rest of the line. */
  n: string;
  text: string;
}

const pct = (part: number, whole: number) => (whole <= 0 ? 0 : Math.min(100, Math.round((Math.max(0, part) / whole) * 1000) / 10));

/** The Used cell: a bar against the limit (dark used, light held) and its line. */
export function couponUse(coupon: Coupon): CouponUse {
  const limit = couponLimit(coupon);
  const held = coupon.reserved > 0 ? `, ${count(coupon.reserved)} unpaid holding it` : "";
  if (limit === null) {
    return { bar: null, n: count(coupon.used), text: ` paid ${plural(coupon.used, "order", "orders")}, no use limit${held}` };
  }
  const of = coupon.kind === "single_use" ? ` of ${count(limit)} ${plural(limit, "code", "codes")}` : ` of ${count(limit)}`;
  return {
    bar: {
      usedPct: pct(coupon.used, limit),
      heldPct: pct(coupon.used + coupon.reserved, limit),
      label: `${count(coupon.used)} used${coupon.reserved > 0 ? `, ${count(coupon.reserved)} held` : ""}, of ${count(limit)}`,
    },
    n: count(coupon.used),
    text: `${of}${held}`,
  };
}

/** The Coupon cell's last line. */
export function expiryLine(coupon: Coupon, now: number, format: (iso: string) => string): string {
  if (!coupon.expiresAt) return "No expiry";
  return `${isExpired(coupon, now) ? "Expired" : "Expires"} ${format(coupon.expiresAt)}`;
}

/** The Code cell's line under the code or the count. */
export function codeLine(coupon: Coupon): string {
  return coupon.kind === "single_use"
    ? `${count(coupon.codeCount)} single-use ${plural(coupon.codeCount, "code", "codes")}`
    : "One code for everyone";
}

export interface Standing {
  on: number;
  off: number;
  used: number;
  held: number;
  /** The list stopped at the API's 200, so the counts cover the newest 200 only. */
  capped: boolean;
}

/** The strip's two counts, from the coupons the page loaded. */
export function standing(coupons: readonly Coupon[]): Standing {
  return {
    on: coupons.filter((c) => c.active).length,
    off: coupons.filter((c) => !c.active).length,
    used: coupons.reduce((n, c) => n + Math.max(0, c.used), 0),
    held: coupons.reduce((n, c) => n + Math.max(0, c.reserved), 0),
    capped: coupons.length >= MAX_LISTED_COUPONS,
  };
}

export function standingLines(s: Standing, total: number): { onThen: string; usedThen: string } {
  const onThen =
    total === 0
      ? "None made yet."
      : `${s.off > 0 ? `${count(s.off)} off. ` : ""}One that’s expired or used up is refused even while on.`;
  const usedThen = `Refunded ones included.${
    s.held > 0 ? ` ${count(s.held)} unpaid ${plural(s.held, "order holds", "orders hold")} one now.` : ""
  }${s.capped ? ` Counted over the newest ${MAX_LISTED_COUPONS} coupons.` : ""}`;
  return { onThen, usedThen };
}

export interface Readiness {
  ok: boolean;
  /** The bold start of the line. */
  lead: string;
  text: string;
  link: { label: string; page: "sales" | "gallery-mode" | "overview" };
}

/**
 * Whether runners can use a coupon now, by the API's own checks (coupons_routes.py check_coupon
 * and orders_routes.py): the gallery must be Paid, the event live (published) and selling on
 * (the event's payment settings). `payments` is null when that read failed.
 */
export function readiness(
  event: { galleryMode: string; status: string },
  payments: { enabled: boolean } | null,
): Readiness {
  const no = "Coupons don’t work now:";
  if (event.galleryMode !== "paid") {
    const mode = event.galleryMode === "prepaid" ? "Prepaid" : "Free";
    return { ok: false, lead: no, text: `the gallery is ${mode}, so nothing is sold.`, link: { label: "Gallery mode", page: "gallery-mode" } };
  }
  if (event.status !== "published") {
    return { ok: false, lead: no, text: "the event isn’t live, so runners can’t buy.", link: { label: "Overview", page: "overview" } };
  }
  if (payments === null) {
    return { ok: false, lead: "Selling not checked:", text: "it could not be read just now. Coupons work only while selling is on.", link: { label: "Sales and refunds", page: "sales" } };
  }
  if (!payments.enabled) {
    return { ok: false, lead: no, text: "selling is off.", link: { label: "Sales and refunds", page: "sales" } };
  }
  return { ok: true, lead: "Coupons work now:", text: "the gallery is Paid and selling is on.", link: { label: "Sales and refunds", page: "sales" } };
}

export interface PreviewPrice {
  productKind: string;
  currency: string;
  priceMinor: string;
}

export interface PreviewItem {
  kind: ProductKind;
  what: string;
  pays: string;
}

const PRODUCTS: ReadonlyArray<{ kind: ProductKind; name: string }> = [
  { kind: "single_photo", name: "A single photo" },
  { kind: "all_event_photos", name: "The all-photos package" },
];

/** What the coupon would cover, at this event's prices. */
export function previewKinds(appliesTo: CouponAppliesTo): ProductKind[] {
  return PRODUCTS.map((p) => p.kind).filter((kind) => appliesTo === "any" || appliesTo === kind);
}

/**
 * The money preview: what a runner pays for each covered product at this event's prices,
 * with the API's own rounding (coupons.py discount_for: the discount rounds down; the web's
 * couponDiscount mirrors it). Fotosho's 20% and what the organizer gets are not worked out
 * here: the fee code has not changed and its rounding is undecided.
 */
export function preview(prices: readonly PreviewPrice[], percentOff: number, appliesTo: CouponAppliesTo): PreviewItem[] {
  const items: PreviewItem[] = [];
  for (const product of PRODUCTS) {
    if (!previewKinds(appliesTo).includes(product.kind)) continue;
    const price = prices.find((p) => p.productKind === product.kind);
    if (!price || !/^\d{1,18}$/.test(price.priceMinor)) continue;
    const off = couponDiscount({ name: "", percentOff, appliesTo }, product.kind, price.priceMinor);
    if (off === null) continue;
    items.push({
      kind: product.kind,
      what: `${product.name}, ${formatMoneyShort(price.priceMinor, price.currency)}`,
      pays: formatMoneyShort((BigInt(price.priceMinor) - BigInt(off)).toString(), price.currency),
    });
  }
  return items;
}

/** The preview's closing line for the chosen discount. */
export function previewNote(percentOff: number): string {
  if (percentOff >= 100) return "A 100% coupon takes no payment: runners get the photos straight away.";
  return `The discount rounds down, so a runner never pays less than ${100 - percentOff}% of the price.`;
}

/** Why the preview has nothing to show for the chosen products. */
export function previewMissing(prices: readonly PreviewPrice[] | null, appliesTo: CouponAppliesTo): string | null {
  if (prices === null) return "This event’s prices could not be loaded just now.";
  const kinds = previewKinds(appliesTo);
  const missing = kinds.filter((kind) => !prices.some((p) => p.productKind === kind));
  if (missing.length === kinds.length) {
    return appliesTo === "any"
      ? "No prices are set yet. Set them on Prices and fees to see what runners pay."
      : `No price is set for ${appliesTo === "single_photo" ? "single photos" : "the all-photos package"} yet.`;
  }
  return null;
}
