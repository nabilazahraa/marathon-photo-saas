/**
 * P5-011: what the runner's gallery offers for each photo and in its buy bar. Pure and
 * shared by the server page and the browser view; it reads only what the orders API already
 * returns (mode, prices, the runner's orders and entitlements). It decides what to show.
 * The API still prices every order itself and checks ownership on every download.
 */
import type { CatalogPrice, EntitlementList, Order, OrderList } from "./orders.ts";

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

/** True when the ticked photos already cost at least as much as the package. */
export function packageBeatsSelection(shop: Pick<GalleryShop, "single" | "package">, count: number): boolean {
  if (!shop.package || !shop.single || shop.single.currency !== shop.package.currency) return false;
  const total = selectionTotal(shop.single, count);
  const packagePrice = minor(shop.package.priceMinor);
  return total !== null && packagePrice !== null && count > 0 && BigInt(total) >= packagePrice;
}

const NOTHING: GalleryShop = {
  kind: "none",
  ownsAll: false,
  downloadsOpen: false,
  owned: [],
  paying: [],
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

  const unfinished: UnfinishedOrder[] = [];
  const paying = new Set<string>();
  let packagePaying = false;
  for (const order of list.orders) {
    if (order.state !== "pending" && order.state !== "awaiting_payment") continue;
    unfinished.push({
      id: order.id,
      orderReference: order.orderReference,
      state: order.state,
      totalMinor: order.totalMinor,
      currency: order.currency,
      label: orderLabel(order),
    });
    if (order.state !== "awaiting_payment") continue;
    for (const item of order.items) {
      if (item.productKind === "all_event_photos") packagePaying = true;
      else if (item.photoId) paying.add(item.photoId);
    }
  }

  const shared = { ownsAll, downloadsOpen, owned, paying: [...paying], unfinished };
  if (ownsAll) return { ...NOTHING, ...shared, unfinished: [] };
  if (list.galleryMode === "free") return { ...NOTHING, ...shared, kind: "free" };
  if (list.galleryMode === "prepaid") return { ...NOTHING, ...shared, kind: "prepaid" };
  if (!list.paymentsReady) return { ...NOTHING, ...shared };

  const find = (kind: CatalogPrice["productKind"]) => {
    const price = list.prices.find((entry) => entry.productKind === kind) ?? null;
    return price && minor(price.priceMinor) !== null ? price : null;
  };
  const single = find("single_photo");
  const total = Number.isInteger(totalCount) && totalCount > 0 ? totalCount : 0;
  const remaining = Math.max(total - owned.length, 0);
  const pkg = !packagePaying && packageWorthOffering(find("all_event_photos"), single, remaining) ? find("all_event_photos") : null;
  if (!single && !pkg) return { ...NOTHING, ...shared };
  return { ...shared, kind: "paid", single, package: pkg };
}

/** What one photo's tile shows. */
export function tileState(shop: GalleryShop, photoId: string): TileState {
  if (shop.downloadsOpen && (shop.ownsAll || shop.owned.includes(photoId))) return "owned";
  if (shop.ownsAll || shop.owned.includes(photoId)) return "plain";
  if (shop.paying.includes(photoId)) return "paying";
  return shop.kind === "paid" && shop.single ? "buyable" : "plain";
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
