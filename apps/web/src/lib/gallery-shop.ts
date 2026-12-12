/**
 * P5-011: what the runner's gallery offers for each photo and in its buy bar. Pure and
 * shared by the server page and the browser view; it reads only what the orders API already
 * returns (mode, prices, the runner's orders and entitlements). It decides what to show.
 * The API still prices every order itself and checks ownership on every download.
 */
import {
  safePaymentUrl,
  type CatalogPrice,
  type CheckoutResult,
  type EntitlementList,
  type Order,
  type OrderCreated,
  type OrderList,
  type ProductKind,
} from "./orders.ts";

/** The API's limit on lines in one order (schemas_orders.MAX_ORDER_ITEMS). */
export const MAX_SELECTION = 100;

export type TileState =
  /** The runner owns it and the gallery is open: a Download button. */
  | "owned"
  /** In an order whose payment has started: not selectable until that order is settled. */
  | "paying"
  /** Can be ticked and bought singly. */
  | "buyable"
  /** A preview only. */
  | "plain";

export type ShopKind =
  /** Nothing to offer (not on sale, payments off, or the offer could not be read). */
  | "none"
  /** Access comes with a race voucher; nothing is sold. */
  | "prepaid"
  /** A free event whose access the runner has not taken yet. */
  | "free"
  /** Single photos, the package, or both are on sale. */
  | "paid";

export interface UnfinishedOrder {
  id: string;
  orderReference: string;
  /** pending: payment never started. awaiting_payment: started and not confirmed. */
  state: "pending" | "awaiting_payment";
  totalMinor: string;
  currency: string;
  /** "2 photos", "All your photos" or both. */
  label: string;
  /** A not-started order that overlaps a payment in progress: it cannot be paid until that settles. */
  blocked: boolean;
}

export interface GalleryShop {
  kind: ShopKind;
  ownsAll: boolean;
  /** Downloads work only while the gallery is open and the entitlements were read. */
  downloadsOpen: boolean;
  /** Photos owned through single purchases. */
  owned: string[];
  /** Photos in orders awaiting payment. */
  paying: string[];
  /** A payment for all the runner's photos has started: nothing else is sold until it settles. */
  allPaying: boolean;
  /** Single photos are on sale to this runner (a price exists and no package payment is open). */
  canTick: boolean;
  /** Price of one photo, when single photos are on sale. */
  single: CatalogPrice | null;
  /** The all-photos package, only when it should be offered to this runner. */
  package: CatalogPrice | null;
  unfinished: UnfinishedOrder[];
}

function minor(value: string): bigint | null {
  return /^\d{1,18}$/.test(value) ? BigInt(value) : null;
}

/** "2 photos", "All your photos" or "All your photos and 1 photo". */
export function orderLabel(order: Pick<Order, "items">): string {
  const singles = order.items.filter((item) => item.productKind === "single_photo").length;
  const parts: string[] = [];
  if (order.items.some((item) => item.productKind === "all_event_photos")) parts.push("All your photos");
  if (singles) parts.push(singles === 1 ? "1 photo" : `${singles} photos`);
  return parts.join(" and ");
}

/** Total for `count` single photos in minor units, or null when the price is malformed. */
export function selectionTotal(single: CatalogPrice | null, count: number): string | null {
  const price = single ? minor(single.priceMinor) : null;
  if (price === null || !Number.isInteger(count) || count < 0) return null;
  return (price * BigInt(count)).toString();
}

/**
 * Owner decision (11 Dec 2026): offer the package only when it costs less than the runner's
 * remaining photos bought singly. With no single price, or prices in different currencies,
 * there is nothing to compare, so the package is offered whenever photos remain.
 */
export function packageWorthOffering(
  pkg: CatalogPrice | null,
  single: CatalogPrice | null,
  remainingPhotos: number,
): boolean {
  if (!pkg || remainingPhotos <= 0) return false;
  const packagePrice = minor(pkg.priceMinor);
  if (packagePrice === null) return false;
  if (!single || single.currency !== pkg.currency) return true;
  const allSingly = selectionTotal(single, remainingPhotos);
  return allSingly === null || packagePrice < BigInt(allSingly);
}

/** True when the ticked photos already cost more than the package. */
export function packageBeatsSelection(shop: Pick<GalleryShop, "single" | "package">, count: number): boolean {
  if (!shop.package || !shop.single || shop.single.currency !== shop.package.currency) return false;
  const total = selectionTotal(shop.single, count);
  const packagePrice = minor(shop.package.priceMinor);
  return total !== null && packagePrice !== null && count > 0 && BigInt(total) > packagePrice;
}

type Line = { productKind: ProductKind; photoId?: string | null };

/**
 * True when paying for `lines` now would overlap a payment already in progress, so the same
 * photo could be paid for twice: the package beside any open payment, or single photos
 * beside an open package payment or already in one. The API refuses only the same photo
 * or the same package twice, so the website checks the rest. `exceptOrderId` is the order
 * being continued, which does not overlap itself.
 */
export function overlapsOpenPayment(orders: readonly Order[], lines: readonly Line[], exceptOrderId?: string): boolean {
  const open = orders.filter((order) => order.state === "awaiting_payment" && order.id !== exceptOrderId);
  if (open.length === 0) return false;
  if (lines.some((line) => line.productKind === "all_event_photos")) return true;
  const paying = new Set<string>();
  for (const order of open) {
    for (const item of order.items) {
      if (item.productKind === "all_event_photos") return true;
      if (item.photoId) paying.add(item.photoId.toLowerCase());
    }
  }
  return lines.some((line) => typeof line.photoId === "string" && paying.has(line.photoId.toLowerCase()));
}

/** A gallery form's event equals the signed-in session's event. The form's value is only
 * compared: a missing, malformed or different value is not the same event. */
export function sameEvent(formEvent: unknown, sessionEvent: string | null): boolean {
  return typeof formEvent === "string" && UUID.test(formEvent) && sessionEvent !== null && formEvent.toLowerCase() === sessionEvent.toLowerCase();
}

/** Enter in a tick box would submit the buy form; ticking must never buy. */
export function keepEnterFromBuying(event: { key: string; preventDefault(): void }): void {
  if (event.key === "Enter") event.preventDefault();
}

/** Forget a tab's ticked photos; storage that is missing or refuses is ignored. */
export function forgetSelection(storage: Pick<Storage, "removeItem"> | null | undefined, key: string): void {
  try {
    storage?.removeItem(key);
  } catch {
    // Storage is unavailable (private mode): nothing to forget.
  }
}

const NOTHING: GalleryShop = {
  kind: "none",
  ownsAll: false,
  downloadsOpen: false,
  owned: [],
  paying: [],
  allPaying: false,
  canTick: false,
  single: null,
  package: null,
  unfinished: [],
};

/**
 * The shop for one runner. `totalCount` is the number of photos in their gallery. A null
 * `list` (the orders service did not answer) leaves a plain gallery of previews.
 */
export function galleryShop(
  list: OrderList | null | undefined,
  entitlements: EntitlementList | null | undefined,
  totalCount: number,
): GalleryShop {
  if (!list) return NOTHING;
  const downloadsOpen = entitlements?.galleryOpen === true;
  const held = entitlements?.entitlements ?? [];
  const ownsAll = list.ownsAllEventPhotos || held.some((entry) => entry.accessKind === "event_all");
  const owned = [...new Set(held.flatMap((entry) => (entry.accessKind === "photo" && entry.photoId ? [entry.photoId] : [])))];

  const shared = { ownsAll, downloadsOpen, owned };
  if (ownsAll) return { ...NOTHING, ...shared };
  if (list.galleryMode === "free") return { ...NOTHING, ...shared, kind: "free" };
  if (list.galleryMode === "prepaid") return { ...NOTHING, ...shared, kind: "prepaid" };
  // Unfinished orders matter only where they can still be paid.
  if (!list.paymentsReady) return { ...NOTHING, ...shared };

  const unfinished: UnfinishedOrder[] = [];
  const paying = new Set<string>();
  let allPaying = false;
  let anyPaying = false;
  for (const order of list.orders) {
    if (order.state !== "pending" && order.state !== "awaiting_payment") continue;
    unfinished.push({
      id: order.id,
      orderReference: order.orderReference,
      state: order.state,
      totalMinor: order.totalMinor,
      currency: order.currency,
      label: orderLabel(order),
      blocked: order.state === "pending" && overlapsOpenPayment(list.orders, order.items, order.id),
    });
    if (order.state !== "awaiting_payment") continue;
    anyPaying = true;
    for (const item of order.items) {
      if (item.productKind === "all_event_photos") allPaying = true;
      else if (item.photoId) paying.add(item.photoId);
    }
  }

  const find = (kind: CatalogPrice["productKind"]) => {
    const price = list.prices.find((entry) => entry.productKind === kind) ?? null;
    return price && minor(price.priceMinor) !== null ? price : null;
  };
  const single = find("single_photo");
  const total = Number.isInteger(totalCount) && totalCount > 0 ? totalCount : 0;
  const remaining = Math.max(total - owned.length, 0);
  // The API lets a package and single photos be paid for side by side, which would charge
  // twice for the same photo. So while any payment is open the package is not offered, and
  // while a package payment is open nothing can be ticked.
  const pkg = !anyPaying && packageWorthOffering(find("all_event_photos"), single, remaining) ? find("all_event_photos") : null;
  const canTick = single !== null && !allPaying;
  if (!canTick && !pkg && unfinished.length === 0) return { ...NOTHING, ...shared };
  return { ...shared, kind: "paid", paying: [...paying], allPaying, canTick, single, package: pkg, unfinished };
}

/** What one photo's tile shows. */
export function tileState(shop: GalleryShop, photoId: string): TileState {
  // Owned photos are never sold again; Download shows only while the gallery is open.
  if (shop.ownsAll || shop.owned.includes(photoId)) return shop.downloadsOpen ? "owned" : "plain";
  if (shop.allPaying || shop.paying.includes(photoId)) return "paying";
  return shop.kind === "paid" && shop.canTick ? "buyable" : "plain";
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Ticked photo ids restored from the browser's session storage: well-formed ids only,
 * no duplicates, never more than one order can hold. Anything else restores nothing. */
export function restoreSelection(stored: string | null | undefined): string[] {
  if (!stored) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(stored);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  const ids = parsed.filter((value): value is string => typeof value === "string" && UUID.test(value));
  return [...new Set(ids.map((id) => id.toLowerCase()))].slice(0, MAX_SELECTION);
}

/** The ticks a freshly shown page starts with: this tab's stored ticks plus any box ticked
 * before the scripts loaded, without photos on this page that can no longer be bought. */
export function startingSelection(
  restored: readonly string[],
  tickedOnPage: readonly string[],
  onPage: ReadonlySet<string>,
  buyable: ReadonlySet<string>,
): string[] {
  return [...new Set([...restored, ...tickedOnPage])].filter((id) => !onPage.has(id) || buyable.has(id)).slice(0, MAX_SELECTION);
}

/** Ticking adds the photo at the end; unticking removes it. Never more than one order holds. */
export function toggleSelection(selected: readonly string[], photoId: string, ticked: boolean): string[] {
  const rest = selected.filter((id) => id !== photoId);
  if (!ticked) return rest;
  return rest.length >= MAX_SELECTION ? [...selected] : [...rest, photoId];
}

export type Purchase =
  | { ok: true; orderIdField: "newOrderId" | "packageOrderId"; items: Array<{ productKind: ProductKind; photoId?: string }> }
  | { ok: false; failure: "nothing_selected" | "invalid" };

/**
 * What a submitted buy form asks for: the package (buy=package, any ticks ignored) or the
 * ticked photos. Only well-formed ids pass; duplicates collapse; more than one order holds
 * is refused. Nothing here is a price: the API prices the order.
 */
export function purchaseFrom(buy: unknown, photoIds: readonly unknown[]): Purchase {
  if (buy === "package") return { ok: true, orderIdField: "packageOrderId", items: [{ productKind: "all_event_photos" }] };
  if (photoIds.length === 0) return { ok: false, failure: "nothing_selected" };
  const ids: string[] = [];
  for (const value of photoIds) {
    if (typeof value !== "string" || !UUID.test(value)) return { ok: false, failure: "invalid" };
    ids.push(value.toLowerCase());
  }
  const unique = [...new Set(ids)];
  if (unique.length > MAX_SELECTION) return { ok: false, failure: "invalid" };
  return { ok: true, orderIdField: "newOrderId", items: unique.map((photoId) => ({ productKind: "single_photo" as const, photoId })) };
}

export type BuyOutcome =
  /** Go and pay: a real gateway's https page, or the site's own payment page. */
  | { go: "payment"; url: string }
  | { go: "notice"; notice: "granted" | "paid" | "coupon_paid" }
  | { go: "failure" };

/**
 * Where a buy ends up. `checkout` is null when no order was created. Payment is offered only
 * for an order that is waiting for payment; a repeat of an order that is already paid says
 * so, and a repeat of a cancelled or failed one is a failure, not a dead-end payment page.
 * Free access is claimed only when the API says it granted it.
 */
export function buyOutcome(created: OrderCreated, checkout: CheckoutResult | null): BuyOutcome {
  if (!created.order) return created.accessGranted ? { go: "notice", notice: "granted" } : { go: "failure" };
  // P5-013: a coupon that covered the whole order unlocked it with no payment.
  if (created.accessGranted && created.order.state === "paid") return { go: "notice", notice: "coupon_paid" };
  if (!checkout) return { go: "failure" };
  if (checkout.state === "awaiting_payment") {
    return { go: "payment", url: safePaymentUrl(checkout) ?? `/participant/orders/${created.order.id}/pay` };
  }
  return checkout.state === "paid" ? { go: "notice", notice: "paid" } : { go: "failure" };
}

/**
 * P4-011: "This isn't me" shows on photos shown without staff approval (found by face, or
 * since P4-012 by a bib read on a person), except one bought on its own or in a payment already
 * started (the API refuses those too).
 */
export function canHide(
  shop: Pick<GalleryShop, "owned" | "paying">,
  photo: { photoId: string; foundByFace?: boolean },
): boolean {
  return photo.foundByFace === true && !shop.owned.includes(photo.photoId) && !shop.paying.includes(photo.photoId);
}
