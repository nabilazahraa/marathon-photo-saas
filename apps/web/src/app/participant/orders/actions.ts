"use server";

import { redirect, unstable_rethrow } from "next/navigation";
import { buyOutcome, overlapsOpenPayment, purchaseFrom, sameEvent, type BuyOutcome } from "../../../lib/gallery-shop.ts";
import type { DownloadRefusal, LinkResult, ListResult } from "../../../lib/download-all.ts";
import {
  describeOrderError,
  downloadablePhotos,
  failureFor,
  newOrderId,
  OrderApiError,
  parseOrderId,
  parseUuidValue,
  safeDownloadUrl,
  safePaymentUrl,
  type CouponQuote,
  type OrderFailure,
  type OrderNotice,
} from "../../../lib/orders.ts";
import { allGalleryPhotos, participantOrdersClient } from "../../../server/participant-orders.ts";
import { signedInEventId } from "../../../server/participant.ts";

const PAGE = "/participant/orders";

function done(notice: OrderNotice, page: string = PAGE): never {
  redirect(`${page}?n=${notice}`);
}

function failed(failure: OrderFailure, page: string = PAGE): never {
  redirect(`${page}?e=${failure}`);
}

/**
 * P5-011: where a form's result is shown. A form on the runner's gallery says so with
 * from=gallery and its result goes back there; everything else goes to the orders page.
 * The gallery's event comes from the server session, never from the form, so the only
 * thing a form can choose is which of the runner's own two pages it lands on.
 */
async function resultPage(formData: FormData | null): Promise<string> {
  if (formData !== null && formData.get("from") !== "gallery") return PAGE;
  let eventId: string | null = null;
  try {
    eventId = await signedInEventId();
  } catch {
    // The participant service did not answer: fall back to the orders page.
  }
  return eventId ? `/events/${eventId}` : PAGE;
}

/**
 * A gallery form names the event of the page that rendered it. There is one participant
 * session per browser, so a gallery left open in one tab may belong to another event than
 * the one the runner is signed in to now. The form's event is only compared with the
 * session's, never used: on a mismatch nothing is ordered and the runner is sent to the
 * gallery they are signed in to.
 */
async function requireSameEvent(formData: FormData): Promise<void> {
  let eventId: string | null = null;
  try {
    eventId = await signedInEventId();
  } catch {
    failed("failed");
  }
  if (!eventId) failed("unauthenticated");
  if (!sameEvent(formData.get("event"), eventId)) failed("wrong_event", `/events/${eventId}`);
}

/** The id rendered into the form, so a double submit replays one order. */
function orderIdFrom(formData: FormData, field = "newOrderId"): string {
  return parseOrderId(formData.get(field)) ?? newOrderId();
}

async function client() {
  const found = await participantOrdersClient();
  if (!found) failed("unauthenticated");
  return found;
}

/** All-event package in paid mode; in free mode the same call grants free access. */
export async function buyPackage(formData: FormData): Promise<void> {
  if (formData.get("from") === "gallery") await requireSameEvent(formData);
  const orders = await client();
  let notice: OrderNotice = "created";
  try {
    const created = await orders.create(orderIdFrom(formData), [{ productKind: "all_event_photos" }]);
    if (created.accessGranted) notice = "granted";
    else if (created.supersededOrderIds.length > 0) notice = "created_replaced";
    else if (created.ownedPhotoOverlap.length > 0) notice = "created_overlap";
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  // An order (paid mode) is continued from the orders page; free access shows where it was asked for.
  done(notice, notice === "granted" ? await resultPage(formData) : PAGE);
}

/**
 * P5-011: buy from the gallery in one step: place the order, start its checkout and go to
 * payment. The ticked photos (or buy=package for all the runner's photos) are all the form
 * chooses; the API prices the order from the organizer's settings and refuses photos that
 * are not the runner's. A repeat of the same submit replays the same order and checkout.
 */
export async function buyNow(formData: FormData): Promise<void> {
  await requireSameEvent(formData);
  const purchase = purchaseFrom(formData.get("buy"), formData.getAll("photoId"));
  if (!purchase.ok) failed(purchase.failure, await resultPage(formData));
  const orders = await client();
  let outcome: BuyOutcome = { go: "failure" };
  const orderId = orderIdFrom(formData, purchase.orderIdField);
  try {
    // The page may be stale (browser Back, a second tab): look at the runner's orders now.
    // This submit's own order is left out, so a double click replays it instead of being
    // refused as overlapping itself.
    if (overlapsOpenPayment((await orders.list()).orders, purchase.items, orderId)) throw new OrderApiError(409, "in_open_order");
    // P5-013: the coupon typed in the buy bar, if any. The API checks and prices it.
    const created = await orders.create(orderId, purchase.items, formData.get("couponCode"));
    outcome = buyOutcome(created, created.order ? await orders.checkout(created.order.id) : null);
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  if (outcome.go === "payment") redirect(outcome.url);
  if (outcome.go === "notice") done(outcome.notice, await resultPage(formData));
  failed("failed", await resultPage(formData));
}

export async function startCheckout(formData: FormData): Promise<void> {
  const orderId = parseUuidValue(formData.get("orderId"));
  if (!orderId) failed("invalid", await resultPage(formData));
  const orders = await client();
  let next: string = `${PAGE}/${orderId}/pay`;
  try {
    // An order whose payment never started must not start beside a payment that overlaps it.
    const mine = (await orders.list()).orders;
    const order = mine.find((entry) => entry.id === orderId);
    if (order?.state === "pending" && overlapsOpenPayment(mine, order.items, order.id)) throw new OrderApiError(409, "in_open_order");
    const result = await orders.checkout(orderId);
    next = safePaymentUrl(result) ?? next;
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  // A real gateway's payment page, or the test payment page on test stacks.
  redirect(next);
}

/** The test payment page's buttons (test and flagged development stacks only; the API
 * answers 404 elsewhere). The order is paid only through the verified webhook path.
 * P5-011: the runner lands back in their gallery, where bought photos show Download. */
export async function payTestOrder(formData: FormData): Promise<void> {
  const page = await resultPage(null);
  const orderId = parseUuidValue(formData.get("orderId"));
  const outcome = formData.get("outcome");
  if (!orderId || (outcome !== "succeeded" && outcome !== "cancelled")) failed("invalid", page);
  const orders = await client();
  let notice: OrderNotice = "payment_not_completed";
  try {
    const result = await orders.testPayment(orderId, outcome);
    // Say "paid" only when the order really is paid after the verified webhook ran.
    if (result.orderState === "paid") notice = "paid";
    else if (outcome === "cancelled") notice = "payment_cancelled";
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), page);
  }
  done(notice, page);
}

/** P5-003: fetch a fresh short-lived link to the clean original and send the browser there.
 * The link is never stored or shown; each click asks the API again. */
export async function downloadPhoto(formData: FormData): Promise<void> {
  const photoId = parseUuidValue(formData.get("photoId"));
  if (!photoId) failed("invalid", await resultPage(formData));
  const orders = await client();
  let url: string | null = null;
  try {
    url = safeDownloadUrl(await orders.download(photoId));
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  if (!url) failed("failed", await resultPage(formData));
  redirect(url);
}

/** P6-068: why a download was refused, for "Download all". Nothing from the API's body is kept. */
function refusalFor(error: unknown): DownloadRefusal {
  if (!(error instanceof OrderApiError)) return "failed";
  if (error.status === 401) return "ended";
  if (error.reason === "gallery_closed") return "closed";
  return error.status === 404 ? "gone" : "failed";
}

/**
 * P6-068: every photo the signed-in runner may download now, over all gallery pages. The list
 * comes from the session, never from the browser; `event` is only compared, as in buyNow. A
 * list that could not be read in full is refused, so no photo is left out without a word.
 */
export async function listDownloads(event: string | null): Promise<ListResult> {
  try {
    if (event !== null) {
      const current = await signedInEventId();
      if (!current) return { ok: false, why: "ended" };
      if (!sameEvent(event, current)) return { ok: false, why: "other_event" };
    }
    const orders = await participantOrdersClient();
    if (!orders) return { ok: false, why: "ended" };
    const [entitlements, gallery] = await Promise.all([orders.entitlements(), allGalleryPhotos()]);
    if (!entitlements.galleryOpen) return { ok: false, why: "closed" };
    if (!gallery) return { ok: false, why: "ended" };
    const photoIds = downloadablePhotos(entitlements, gallery.photos).map((photo) => photo.photoId);
    return gallery.complete && photoIds.length > 0 ? { ok: true, photoIds } : { ok: false, why: "failed" };
  } catch (error) {
    unstable_rethrow(error);
    const why = refusalFor(error);
    return { ok: false, why: why === "gone" ? "failed" : why };
  }
}

/** P6-068: one photo's link for "Download all". The same API call as downloadPhoto, so the same
 * ownership check and the same record; the link goes only to the runner's own page. */
export async function downloadLink(photoId: string): Promise<LinkResult> {
  const id = parseUuidValue(photoId);
  if (!id) return { ok: false, why: "gone" };
  try {
    const orders = await participantOrdersClient();
    if (!orders) return { ok: false, why: "ended" };
    const url = safeDownloadUrl(await orders.download(id));
    return url ? { ok: true, url } : { ok: false, why: "failed" };
  } catch (error) {
    unstable_rethrow(error);
    return { ok: false, why: refusalFor(error) };
  }
}

/** P4-011: "This isn't me" on a photo shown without staff approval (found by face, or since
 * P4-012 by a bib read on a person). The photo leaves the gallery;
 * staff can put it back in match review. The result shows on the gallery. */
export async function hidePhoto(formData: FormData): Promise<void> {
  const page = await resultPage(formData);
  const photoId = parseUuidValue(formData.get("photoId"));
  if (!photoId) failed("invalid", page);
  const orders = await client();
  try {
    await orders.notMe(photoId);
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof OrderApiError && error.status === 409) {
      failed(error.reason === "already_owned" ? "hide_owned" : "hide_paying", page);
    }
    if (error instanceof OrderApiError && error.status === 404) failed("hide_gone", page);
    failed(failureFor(error), page);
  }
  done("photo_hidden", page);
}

export type CouponCheck = { ok: true; quote: CouponQuote } | { ok: false; message: string };

/** P5-013: "Apply" in the gallery's buy bar. Says what the coupon gives so the bar can show
 * the reduced total; nothing is reserved, and buying prices the coupon again. Only fixed
 * messages come back, never anything from the API's response body. */
export async function checkCoupon(code: string): Promise<CouponCheck> {
  const orders = await participantOrdersClient();
  if (!orders) return { ok: false, message: describeOrderError(new OrderApiError(401, null)) };
  try {
    return { ok: true, quote: await orders.checkCoupon(code) };
  } catch (error) {
    unstable_rethrow(error);
    return { ok: false, message: describeOrderError(error) };
  }
}
