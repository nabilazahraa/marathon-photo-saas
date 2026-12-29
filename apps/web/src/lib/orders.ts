/**
 * P5-001 participant orders: types, fixed messages and a small server-side client.
 *
 * Runs only inside the Next.js server. The participant session token is sent as the API's
 * participant cookie and never reaches the browser; mutations carry the web origin, which
 * the API checks. New orders carry a client-chosen UUIDv4 id so a retry is idempotent. Error bodies are reduced to status plus a whitelisted reason code; no
 * body, URL or token is logged or rethrown.
 */

export type GalleryMode = "free" | "prepaid" | "paid";
export type ProductKind = "single_photo" | "all_event_photos";
export type OrderState =
  | "pending"
  | "awaiting_payment"
  | "paid"
  | "failed"
  | "cancelled"
  | "refunded"
  | "partially_refunded";

export interface CatalogPrice { productKind: ProductKind; currency: string; priceMinor: string }
export interface OrderItem {
  id: string;
  productKind: ProductKind;
  photoId: string | null;
  unitPriceMinor: string;
  currency: string;
}
export interface Order {
  id: string;
  orderReference: string;
  state: OrderState;
  currency: string;
  totalMinor: string;
  createdAt: string;
  paidAt: string | null;
  items: OrderItem[];
  /** P5-013: the line total before the coupon, the coupon's discount and the coupon. */
  subtotalMinor?: string;
  discountMinor?: string;
  coupon?: OrderCoupon | null;
}
export interface OrderCoupon { name: string; percentOff: number }
export type CouponAppliesTo = "single_photo" | "all_event_photos" | "any";
/** P5-013: what a coupon gives; the API prices it again when the order is placed. */
export interface CouponQuote { name: string; percentOff: number; appliesTo: CouponAppliesTo }
export interface OrderList {
  galleryMode: GalleryMode;
  paymentsReady: boolean;
  ownsAllEventPhotos: boolean;
  prices: CatalogPrice[];
  orders: Order[];
}
export interface OrderCreated {
  galleryMode: GalleryMode;
  order: Order | null;
  accessGranted: boolean;
  ownedPhotoOverlap: string[];
  supersededOrderIds: string[];
}
export interface CheckoutResult {
  orderId: string;
  state: OrderState;
  paymentUrl?: string | null;
  /** P5-012: when present, the browser must POST exactly these fields to paymentUrl. */
  paymentFields?: Record<string, string> | null;
}
// P5-003: what the runner owns and short-lived download links.
export interface Entitlement {
  id: string;
  accessKind: "photo" | "event_all";
  photoId: string | null;
  grantReason: "purchase" | "free_event" | "manual";
  validUntil: string | null;
}
export interface EntitlementList {
  galleryOpen: boolean;
  entitlements: Entitlement[];
  /** P6-054: photos the bought package still covers although the gallery hides them now, such
   * as while matches are re-checked. Absent from an API older than this field. */
  packagePhotoIds?: string[];
}
export interface DownloadLink { url: string; expiresAt: string }

/** A photo the runner may download, with its watermarked thumbnail when the gallery has it. */
export interface DownloadablePhoto { photoId: string; thumbnailUrl: string | null }

/**
 * P5-008: the photos that get a Download button. "All my photos" covers every photo in the
 * runner's gallery, and those the API says it still covers while the gallery hides them
 * (P6-054); single purchases cover their own photos (and are listed in both cases). Nothing while the gallery is
 * closed. The API still checks ownership on every download; this only decides what to show.
 */
export function downloadablePhotos(
  entitlements: EntitlementList | null | undefined,
  gallery: ReadonlyArray<{ photoId: string; thumbnailUrl: string }>,
): DownloadablePhoto[] {
  if (!entitlements?.galleryOpen) return [];
  const all = entitlements.entitlements.some((entry) => entry.accessKind === "event_all");
  const thumbnails = new Map(gallery.map((photo) => [photo.photoId, photo.thumbnailUrl]));
  const singles = entitlements.entitlements.flatMap((entry) =>
    entry.accessKind === "photo" && entry.photoId ? [entry.photoId] : [],
  );
  // "All my photos" covers the gallery; single purchases stay listed even if the gallery
  // could not be loaded.
  const chosen = all
    ? [...gallery.map((photo) => photo.photoId), ...(entitlements.packagePhotoIds ?? []), ...singles]
    : singles;
  return [...new Set(chosen)].map((photoId) => ({ photoId, thumbnailUrl: thumbnails.get(photoId) ?? null }));
}

/** Only an https link from the API is followed; anything else is treated as a failure. */
export function safeDownloadUrl(link: DownloadLink): string | null {
  try {
    const url = new URL(link.url);
    return url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

/** A provider payment page that is opened by a plain link, followed only over https.
 * With the free test adapter there is none and checkout goes to the test payment page; a
 * gateway that needs a form post (PayFast) goes through that page too, see paymentForm. */
export function safePaymentUrl(result: CheckoutResult): string | null {
  if (!result.paymentUrl || result.paymentFields) return null;
  try {
    const url = new URL(result.paymentUrl);
    return url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

/** P5-012: the form the runner's browser posts to open the gateway's payment page. */
export interface PaymentForm { action: string; fields: Array<[string, string]> }

const PAYMENT_FIELD_NAME = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);

/** An API address the website can relay the simulation's forms to: https, or plain http on
 * this computer. Null otherwise, so the page never shows a form that cannot work. */
export function paymentApiOrigin(apiBaseUrl: string | null): string | null {
  if (!apiBaseUrl) return null;
  try {
    const api = new URL(apiBaseUrl);
    const usable =
      (api.protocol === "https:" || (api.protocol === "http:" && LOCAL_HOSTS.has(api.hostname))) && !api.username && !api.password;
    return usable ? api.origin : null;
  } catch {
    return null;
  }
}

const SIMULATOR_PAGE = /^\/v1\/payment-simulator\/[A-Za-z]+(?:\/[A-Za-z]+)*$/;

/** Where a payment form may be posted: the PayFast simulation's page (a path without a host,
 * posted to this site, which relays it to the API: src/lib/payment-simulator-relay.ts; the
 * site needs a usable API address for that) or an https page elsewhere (a real gateway). */
function paymentAddress(value: string, apiBaseUrl: string | null): string | null {
  try {
    if (value.startsWith("/")) {
      return paymentApiOrigin(apiBaseUrl) && SIMULATOR_PAGE.test(value) ? value : null;
    }
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.toString() : null;
  } catch {
    return null;
  }
}

/**
 * P5-012: PayFast's payment page is opened by a form post from the runner's browser, not by
 * a link. The API supplies the address and every field; this only checks their shape, and
 * keeps the simulation's page on this site (which relays it to the API). Null when checkout gave no form, or one that cannot
 * be used: the caller then shows the order instead of posting anything.
 */
export function paymentForm(result: CheckoutResult, apiBaseUrl: string | null): PaymentForm | null {
  const fields = result.paymentFields;
  if (result.state !== "awaiting_payment" || !result.paymentUrl || !fields || typeof fields !== "object") return null;
  const entries = Object.entries(fields);
  if (entries.length === 0 || entries.length > 64) return null;
  for (const [name, value] of entries) {
    if (!PAYMENT_FIELD_NAME.test(name) || typeof value !== "string" || value.length > 4096) return null;
  }
  const action = paymentAddress(result.paymentUrl, apiBaseUrl);
  return action ? { action, fields: entries as Array<[string, string]> } : null;
}

export type TestPaymentOutcome = "succeeded" | "cancelled";
export interface TestPaymentResult { status: string; orderState: OrderState }

export const REASONS = [
  "already_owned",
  "in_open_order",
  "prepaid_gallery",
  "gallery_closed",
  "payments_not_ready",
  "price_unavailable",
  "order_id_reused",
  "gallery_mode_changed",
  "item_unavailable",
  // P5-013 coupons
  "coupon_invalid",
  "coupon_expired",
  "coupon_used_up",
  "coupon_already_used",
  "coupon_not_applicable",
  "coupon_rate_limited",
  "coupon_hold_expired",
] as const;
export type Reason = (typeof REASONS)[number];

const REASON_MESSAGES: Record<Reason, string> = {
  already_owned: "You already own this. You can download it now.",
  in_open_order: "This is already in an order you started paying for. Finish or cancel that payment first.",
  prepaid_gallery: "Photos for this event are prepaid. Access comes with your race voucher.",
  gallery_closed: "This gallery is not open for purchases.",
  payments_not_ready: "The organizer has not set up payments yet. Try again later.",
  price_unavailable: "This item is not on sale right now.",
  order_id_reused: "That order was already placed with different items. Reload the page.",
  gallery_mode_changed: "The organizer changed how this gallery is sold. Reload the page.",
  item_unavailable: "A photo in this order is no longer available to you. Start a new order.",
  coupon_invalid: "That coupon code is not valid for this event. Check it and try again.",
  coupon_expired: "That coupon has expired.",
  coupon_used_up: "That coupon has been used up.",
  coupon_already_used: "You have already used this coupon.",
  coupon_not_applicable: "That coupon does not apply to what you chose.",
  coupon_rate_limited: "Too many wrong coupon codes. Try again in an hour.",
  coupon_hold_expired: "This order's coupon was held for 30 minutes and has lapsed. Buy the photos again with the coupon.",
};

export function isReason(value: unknown): value is Reason {
  return typeof value === "string" && (REASONS as readonly string[]).includes(value);
}

export function reasonMessage(reason: Reason): string {
  return REASON_MESSAGES[reason];
}

const STATE_LABELS: Record<OrderState, string> = {
  pending: "Not paid",
  awaiting_payment: "Waiting for payment",
  paid: "Paid",
  failed: "Payment failed",
  cancelled: "Cancelled",
  refunded: "Refunded",
  partially_refunded: "Partly refunded",
};

export function stateLabel(state: OrderState): string {
  return STATE_LABELS[state];
}

export function canCheckout(order: Order): boolean {
  return order.state === "pending";
}

export function priceFor(list: OrderList, kind: ProductKind): CatalogPrice | null {
  return list.prices.find((price) => price.productKind === kind) ?? null;
}

/** The participant API session from the value of P4-001's session cookie, or null when the
 * cookie is missing or malformed (a malformed value never reaches a Cookie header). */
/** P5-013: a typed coupon code with spaces and hyphens dropped and letters upper-cased, or
 * null when nothing usable was typed. The API applies the same rule and checks the code. */
export function parseCouponCode(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const code = value.replace(/[\s-]+/g, "").toUpperCase();
  return /^[A-Z0-9]{4,32}$/.test(code) ? code : null;
}

/** P5-013: what a quoted coupon takes off `total` for the chosen product, in minor units. */
export function couponDiscount(quote: CouponQuote | null, productKind: ProductKind, totalMinor: string | null): string | null {
  if (!quote || totalMinor === null || !/^\d{1,18}$/.test(totalMinor)) return null;
  if (quote.appliesTo !== "any" && quote.appliesTo !== productKind) return null;
  return ((BigInt(totalMinor) * BigInt(quote.percentOff)) / 100n).toString();
}

export function participantTokenFrom(cookieValue: string | undefined | null): string | null {
  // Same rule as isOpaque in participant-auth.ts (server-only, so not imported by this
  // module, which client views also load); a test keeps the two in step.
  return typeof cookieValue === "string" && /^[A-Za-z0-9_.-]{16,2048}$/.test(cookieValue) ? cookieValue : null;
}

/** Client-chosen order id (UUIDv4): a retried submit replays the same order. */
export function newOrderId(): string {
  return crypto.randomUUID();
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const UUID4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function parseOrderId(value: unknown): string | null {
  return typeof value === "string" && UUID4.test(value) ? value.toLowerCase() : null;
}

export function parseUuidValue(value: unknown): string | null {
  return typeof value === "string" && UUID.test(value) ? value.toLowerCase() : null;
}

export class OrderApiError extends Error {
  readonly status: number;
  readonly reason: Reason | null;

  constructor(status: number, reason: Reason | null) {
    super(`Order request failed with status ${status}`);
    this.name = "OrderApiError";
    this.status = status;
    this.reason = reason;
  }
}

/** Fixed message for any failure; nothing from the response body is shown. */
export function describeOrderError(error: unknown): string {
  if (error instanceof OrderApiError) {
    if (error.reason) return reasonMessage(error.reason);
    if (error.status === 401) return "Your session has ended. Sign in again.";
    if (error.status === 404) return "That photo or order is not available to you.";
    if (error.status === 422) return "That request was not valid. Reload the page and try again.";
  }
  return "Something went wrong. Try again.";
}

export type FetchLike = (input: string, init: RequestInit) => Promise<Response>;

export interface OrdersClientOptions {
  baseUrl: string;
  token: string;
  origin: string;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
}

export interface OrdersClient {
  list(): Promise<OrderList>;
  get(orderId: string): Promise<Order>;
  create(
    orderId: string,
    items: Array<{ productKind: ProductKind; photoId?: string }>,
    couponCode?: unknown,
  ): Promise<OrderCreated>;
  /** P5-013: what a coupon code gives this runner. */
  checkCoupon(code: string): Promise<CouponQuote>;
  checkout(orderId: string): Promise<CheckoutResult>;
  entitlements(): Promise<EntitlementList>;
  download(photoId: string): Promise<DownloadLink>;
  /** P4-011: "This isn't me" - hide a photo shown without staff approval (face or P4-012 bib). */
  notMe(photoId: string): Promise<void>;
  /** Test stacks only: finish the pretend payment on the test payment page. */
  testPayment(orderId: string, outcome: TestPaymentOutcome): Promise<TestPaymentResult>;
}

export function createOrdersClient(options: OrdersClientOptions): OrdersClient {
  const fetchImpl = options.fetchImpl ?? fetch;
  const base = options.baseUrl.replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? 10_000;

  async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {
      Accept: "application/json",
      Cookie: `participant_session=${options.token}`,
    };
    if (method === "POST") headers.Origin = options.origin;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetchImpl(`${base}/v1/participant/${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      throw new OrderApiError(503, null);
    }
    if (!response.ok) throw new OrderApiError(response.status, await readReason(response));
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  function orderPath(orderId: string): string {
    const id = parseUuidValue(orderId);
    if (!id) throw new OrderApiError(404, null);
    return `orders/${id}`;
  }

  return {
    list: async () => call<OrderList>("GET", "orders"),
    get: async (orderId) => call<Order>("GET", orderPath(orderId)),
    create: async (orderId, items, couponCode) => {
      const id = parseOrderId(orderId);
      if (!id) throw new OrderApiError(422, null);
      const code = parseCouponCode(couponCode);
      // Something typed that cannot be a code is refused, never silently dropped.
      if (!code && typeof couponCode === "string" && couponCode.trim() !== "") throw new OrderApiError(409, "coupon_invalid");
      return call<OrderCreated>("POST", "orders", code ? { orderId: id, items, couponCode: code } : { orderId: id, items });
    },
    checkCoupon: async (code) => {
      const value = parseCouponCode(code);
      if (!value) throw new OrderApiError(409, "coupon_invalid");
      return call<CouponQuote>("POST", "coupons/check", { code: value });
    },
    checkout: async (orderId) => call<CheckoutResult>("POST", `${orderPath(orderId)}/checkout`),
    entitlements: async () => call<EntitlementList>("GET", "entitlements"),
    download: async (photoId) => {
      const id = parseUuidValue(photoId);
      if (!id) throw new OrderApiError(404, null);
      return call<DownloadLink>("POST", `photos/${id}/download`);
    },
    notMe: async (photoId) => {
      const id = parseUuidValue(photoId);
      if (!id) throw new OrderApiError(404, null);
      await call<void>("POST", `photos/${id}/not-me`);
    },
    testPayment: async (orderId, outcome) =>
      call<TestPaymentResult>("POST", `${orderPath(orderId)}/test-payment`, { outcome }),
  };
}

async function readReason(response: Response): Promise<Reason | null> {
  if (response.status !== 409) return null;
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "reason" in body) {
      const reason = (body as { reason: unknown }).reason;
      if (isReason(reason)) return reason;
    }
  } catch {
    // Non-JSON error bodies are ignored; only the status is kept.
  }
  return null;
}

// Redirect flash codes for the purchase page. Only these fixed codes travel in the URL.
const NOTICES = {
  created: "Order created. Continue to payment when you are ready.",
  created_replaced:
    "Order created. It replaces an earlier unpaid order with the same photo, which was cancelled; check your orders below.",
  created_overlap:
    "Order created. It also covers single photos you already own; you will not get them twice.",
  granted: "You now have access to all your photos.",
  checkout: "Checkout started. Your photos are ready once payment is confirmed.",
  // P5-011: these three are shown on the runner's gallery as well as the orders page.
  // P6-037 (round 33): the copy says "ready" for photos the runner may download.
  paid: "Payment received. Your photos are ready to download.",
  payment_cancelled: "Payment cancelled. Nothing was charged.",
  payment_not_completed: "The payment did not complete, so nothing was bought.",
  // P5-013: a coupon covered the whole order.
  coupon_paid: "Coupon applied. Your photos are ready to download.",
  // P4-011: shown on the runner's gallery.
  photo_hidden: "Photo removed from your gallery. If that was a mistake, ask the organizer to put it back.",
} as const;
export type OrderNotice = keyof typeof NOTICES;
const FAILURES = [
  "unauthenticated",
  "not_found",
  "invalid",
  "failed",
  "nothing_selected",
  "wrong_event",
  "hide_owned",
  "hide_paying",
  "hide_gone",
] as const;
export type OrderFailure = Reason | (typeof FAILURES)[number];

export function failureFor(error: unknown): OrderFailure {
  if (error instanceof OrderApiError) {
    if (error.reason) return error.reason;
    if (error.status === 401) return "unauthenticated";
    if (error.status === 404) return "not_found";
    if (error.status === 422) return "invalid";
  }
  return "failed";
}

export function readOrderFlash(params: Record<string, string | string[] | undefined>): {
  notice: string | null;
  error: string | null;
} {
  const n = typeof params.n === "string" ? params.n : null;
  const e = typeof params.e === "string" ? params.e : null;
  const notice = n && Object.hasOwn(NOTICES, n) ? NOTICES[n as OrderNotice] : null;
  let error: string | null = null;
  if (e && isReason(e)) error = reasonMessage(e);
  else if (e === "unauthenticated") error = describeOrderError(new OrderApiError(401, null));
  else if (e === "not_found") error = describeOrderError(new OrderApiError(404, null));
  else if (e === "invalid") error = describeOrderError(new OrderApiError(422, null));
  else if (e === "failed") error = describeOrderError(null);
  else if (e === "nothing_selected") error = "Tick at least one photo first.";
  else if (e === "hide_owned") error = "You bought this photo, so it stays in your gallery. If it is not you, contact the organizer.";
  else if (e === "hide_paying") error = "This photo is in a payment you started. Finish or cancel that payment first, then remove it.";
  else if (e === "hide_gone") error = "That photo is no longer in your gallery, or the organizer has confirmed it, so it cannot be removed here.";
  else if (e === "wrong_event") error = "You were signed in to a different event when you pressed that, so nothing was ordered. Choose your photos here.";
  return { notice, error };
}
